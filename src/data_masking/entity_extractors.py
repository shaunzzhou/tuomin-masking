"""Entity extraction utilities used by the masking pipeline.

This module provides two main extractors:

1. ``RegexEntityExtractor`` – a high-precision rule based matcher for
   structured patterns (phone numbers, IDs, keywords + values, etc.).
2. ``LLMEntityExtractor`` – an optional helper that asks a large language
   model to identify sensitive spans from free-form text.

``CombinedEntityExtractor`` stitches both extractors together and keeps the
external API stable for the rest of the code-base.
"""

from __future__ import annotations

import json
import logging
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

import httpx

logger = logging.getLogger(__name__)

PUNCTUATION_VARIANTS: Dict[str, Tuple[str, ...]] = {
    ",": ("，",),
    "，": (",",),
    ".": ("．", "。"),
    "．": (".",),
    "。": (".",),
    ":": ("：",),
    "：": (":",),
    "(": ("（",),
    "（": ("(",),
    ")": ("）",),
    "）": (")",),
}

# ---------------------------------------------------------------------------
# Regex based extraction
# ---------------------------------------------------------------------------


LABEL_OPTIONS = [
    "person_name",
    "organisation",
    "account_id",
    "password",
    "phone_number",
    "id_number",
    "invoice_number",
    "business_license",
    "address",
    "email",
    "amount",
    "percentage",
    "date",
    "position",
    "relationship",
    # "other",  # Removed: too ambiguous, causes over-classification
    "url",
    "wallet_address",
]

ADDRESS_TRIM_KEYWORDS: Tuple[str, ...] = (
    "财务交易记录",
    "交易单号",
    "银行卡号",
    "转账金额",
    "员工编号",
    "姓名",
    "联系电话",
    "电子邮箱",
    "家庭住址",
    "薪资",
    "紧急联系人",
    "患者ID",
    "诊断结果",
    "主治医生",
    "过敏史",
    "合同编号",
    "甲方",
    "乙方",
    "核心条款",
    "内部员工档案",
    "说明",
    "备注",
)


@dataclass(frozen=True)
class RegexPattern:
    """Configuration for a regex rule.

    Attributes:
        label:      Logical label for the matched entity.
        expression: Regular expression string.
        group:      The regex group index to extract as the entity text.
        confidence: Default confidence score for matches from this pattern.
        description:Optional human readable description for logging/debugging.
        flags:      Regex flags (e.g. re.IGNORECASE).
    """

    label: str
    expression: str
    group: int = 0
    confidence: float = 0.95
    description: str = ""
    flags: int = 0

    def compile(self) -> Tuple[str, re.Pattern[str]]:
        """Return a compiled regex with DOTALL enabled for cross-line matching."""
        return self.label, re.compile(self.expression, self.flags | re.DOTALL)


def _default_regex_patterns() -> List[RegexPattern]:
    """Return the default set of regex patterns for structured data."""

    return [
        # Contact details ----------------------------------------------------
        RegexPattern(
            label="phone_number",
            expression=r"(?<!\d)(?:\+?86[\s-]?)?1[3-9](?:[\s-]?\d){9}(?!\d)",
            description="Chinese mainland mobile numbers (allowing whitespace or hyphen separators)",
        ),
        RegexPattern(
            label="landline_number",
            expression=r"(?<!\d)0\d{2,3}(?:[\s-]?\d){7,8}(?!\d)",
            description="Chinese landline numbers (allowing whitespace or hyphen separators)",
        ),
        RegexPattern(
            label="phone_number",
            expression=r"(?:电话|联系电话|Tel|TEL|Phone|Mobile|Mob\.?)[：:]?\s*(\+?(?:\d[\s-]?){7,16}\d)",
            group=1,
            description="Keyword-prefixed phone numbers allowing international separators",
        ),
        RegexPattern(
            label="phone_number",
            expression=r"(?<!\d)(?:\+|00)(?:\d[\s-]?){7,16}\d(?!\d)",
            description="International phone numbers with +/00 country prefix",
        ),
        RegexPattern(
            label="email",
            expression=r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[A-Za-z]{2,}",
            description="Email addresses",
        ),
        RegexPattern(
            label="url",
            expression=(
                r"((https?://www\.)"
                r"([A-Za-z0-9][A-Za-z0-9\-._~:/?#@!$&'()*+,=%]*"
                r"[A-Za-z0-9/#]))"
            ),
            group=3,
            description="HTTP(S) URLs retaining https://www. prefix",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="url",
            expression=(
                r"((https?://)(?!www\.)"
                r"([A-Za-z0-9][A-Za-z0-9\-._~:/?#@!$&'()*+,=%]*"
                r"[A-Za-z0-9/#]))"
            ),
            group=3,
            description="HTTP(S) URLs retaining scheme prefix",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="url",
            expression=(
                r"(((?<!://)www\.)"
                r"([A-Za-z0-9][A-Za-z0-9\-._~:/?#@!$&'()*+,=%]*"
                r"[A-Za-z0-9/#]))"
            ),
            group=3,
            description="Bare domains retaining www. prefix",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="url",
            expression=(
                r"((ftp://)"
                r"([A-Za-z0-9][A-Za-z0-9\-._~:/?#@!$&'()*+,=%]*"
                r"[A-Za-z0-9/#]))"
            ),
            group=3,
            description="FTP URLs retaining scheme prefix",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="ipv4",
            expression=r"\b(?:25[0-5]|2[0-4]\d|1\d{2}|[1-9]?\d)(?:\.(?:25[0-5]|2[0-4]\d|1\d{2}|[1-9]?\d)){3}\b",
            description="IPv4 address",
        ),
        # Identifiers --------------------------------------------------------
        RegexPattern(
            label="national_id",
            expression=(
                r"\b"
                r"\d{6}"
                r"(?:[\s-]?(?:19|20)\d{2})"
                r"(?:[\s-]?(?:0[1-9]|1[0-2]))"
                r"(?:[\s-]?(?:0[1-9]|[12]\d|3[01]))"
                r"(?:[\s-]?\d{3}[0-9Xx])"
                r"\b"
            ),
            description="Chinese citizen identification number allowing separators",
        ),
        RegexPattern(
            label="passport",
            expression=r"\b[EGSP]\d{7,8}\b",
            description="Chinese passport format",
        ),
        RegexPattern(
            label="national_id",
            expression=r"\b[STFGstfg]\d{7}[A-Za-z]\b",
            description="Singapore NRIC/FIN format",
        ),
        RegexPattern(
            label="national_id",
            expression=r"\b[A-Z]{1,2}\d{6}\([0-9A]\)\b",
            description="Hong Kong identity card format",
        ),
        RegexPattern(
            label="national_id",
            expression=r"\b[A-Z][1289]\d{8}\b",
            description="Taiwan national identification format",
        ),
        RegexPattern(
            label="national_id",
            expression=r"\b\d{3}-\d{2}-\d{4}\b",
            description="US Social Security Number format",
        ),
        RegexPattern(
            label="bank_card",
            expression=r"(?<!\d)(?:\d[\s-]?){15,18}\d(?!\d)",
            description="Generic bank card numbers allowing separators",
        ),
        RegexPattern(
            label="account_number",
            expression=r"(?:账号|帐户|Account Number|Account No\.?)[：:]?\s*([A-Za-z0-9][A-Za-z0-9\s\-]{4,})",
            group=1,
            description="Account numbers with keyword prefixes allowing separators",
        ),
        RegexPattern(
            label="invoice_number",
            expression=(
                r"(?:发票号|发票代码|Invoice No\.?|Invoice#)"
                r"[：:]?\s*([A-Za-z0-9][A-Za-z0-9\s\-]{4,})"
            ),
            group=1,
            description="Invoice identifiers allowing separators",
        ),
        RegexPattern(
            label="id_number",
            expression=(
                r"(?:合同编号|合同号|Contract No\.?|Contract Number)"
                r"[：:]?\s*[“\"']?"
                r"([A-Za-z0-9\-_/\s]{4,})"
                r"[”\"']?"
            ),
            group=1,
            description="Contract numbers with keyword allowing separators",
        ),
        RegexPattern(
            label="account_number",
            expression=r"(?:SWIFT|BIC)[：:]?\s*([A-Z]{4}[A-Z]{2}[A-Z0-9]{2}(?:[A-Z0-9]{3})?)",
            group=1,
            description="SWIFT/BIC codes with keyword prefix",
        ),
        RegexPattern(
            label="account_number",
            expression=r"\b[A-Z]{2}\d{2}[A-Z0-9]{11,30}\b",
            description="Generic IBAN format (country + checksum + BBAN)",
        ),
        RegexPattern(
            label="account_number",
            expression=r"(?:Routing Number|ABA Routing|Routing No\.?)[：:]?\s*(\d{9})",
            group=1,
            description="US ABA routing numbers with keyword prefix",
        ),
        RegexPattern(
            label="business_license",
            expression=r"(?:统一社会信用代码|Social Credit Code)[：:]?\s*([A-Za-z0-9\s]{8,18})",
            group=1,
            description="Chinese business licence number allowing whitespace",
        ),
        RegexPattern(
            label="account_id",
            expression=(
                r"\b"
                r"(?=[A-Za-z0-9_-]{6,40}\b)"
                r"(?=[A-Za-z0-9_-]*\d)"
                r"(?:[A-Za-z0-9]+[_-]){1,4}"
                r"[A-Za-z0-9]+"
                r"\b"
            ),
            description="Multi-part system usernames or IDs such as GRAP_ADMIN_01",
            flags=re.IGNORECASE,
        ),
        # Device / system identifiers ----------------------------------------
        RegexPattern(
            label="id_number",
            expression=r"\b(?:[0-9A-Fa-f]{2}[:-]){5}[0-9A-Fa-f]{2}\b",
            description="MAC address with colon or hyphen separators",
        ),
        RegexPattern(
            label="id_number",
            expression=r"\b[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\b",
            description="UUID/GUID format",
        ),
        RegexPattern(
            label="id_number",
            expression=r"(?:IMEI)[：:\s-]*([0-9]{14,17})",
            group=1,
            description="IMEI number following IMEI keyword",
        ),
        # Money / date -------------------------------------------------------
        RegexPattern(
            label="amount",
            expression=(
                r"(?<!\w)(?:¥|￥|\$)\s*"  # leading currency symbol
                r"("  # capture numeric portion only
                r"\d+"
                r"(?:\s*[,，\.．]\s*\d{3})*"
                r"(?:\s*[,，\.．]\s?\d{1,2})?"
                r")"
                r"(?:\s*(?:万|億|亿)?\s*(?:元|块|人民币|美元|RMB|USD|HKD|AUD|CAD|EUR|GBP|JPY))?"
                r"(?=$|[^0-9A-Za-z_])"
            ),
            group=1,
            description="Currency amounts with symbol",
        ),
        RegexPattern(
            label="amount",
            expression=(
                r"(?<![\w])"
                r"("  # capture numeric portion before currency code
                r"[0-9０-９]+(?:[,，][0-9０-９]{3})*(?:[\.．][0-9０-９]+)?"
                r"|"
                r"[\.．][0-9０-９]+"  # allow .5 BTC style
                r")"
                r"\s*"
                r"(?:"
                r"BTC|ETH|USDT|USDC|USD|EUR|GBP|JPY|AUD|CAD|HKD|SGD|CNY|RMB|KRW|IDR|INR|AED|MYR|THB|PHP|VND|NGN|ZAR|TRY|SAR|NZD|CHF|BCH|LTC|DOT|SOL|BNB|XRP"
                r")"
                r"(?=$|[^0-9A-Za-z_])"
            ),
            group=1,
            description="Numeric amounts followed by currency or token code",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="amount",
            expression=(
                r"(?<![A-Za-z])"
                r"(?:USD|SGD|RMB|CNY|JPY|EUR|GBP|AUD|CAD|HKD|TWD|KRW|MYR|THB|IDR|INR|VND|PHP|CHF|NZD|AED|SAR|ZAR)"
                r"\s*"
                r"(\d{1,3}(?:[,，]\d{3})*(?:[\.．]\d+)?|\d+(?:[\.．]\d+)?)"
                r"(?![A-Za-z])"
            ),
            group=1,
            description="Currency code (e.g. SGD/USD) followed by a numeric amount",
            flags=re.IGNORECASE,
        ),

        RegexPattern(
            label="amount",
            expression=(
                r"(?:人民币|人民幣|金额(?:（大写）)?|金額(?:（大寫）)?|金额\(大写\)|大写金额)"
                r"[：:\s]*"
                r"((?:[零壹贰叁肆伍陆柒捌玖拾佰仟万亿兆]\s*)+"
                r"(?:[元圆圓块塊](?:[零壹贰叁肆伍陆柒捌玖拾佰仟角分厘毫]\s*)*)?)"
                r"(?:整)?"
            ),
            group=1,
            description="Chinese uppercase amounts following keywords",
        ),
        RegexPattern(
            label="amount",
            expression=(
                r"("
                r"(?:[零壹贰叁肆伍陆柒捌玖拾佰仟万亿兆]\s*)+"
                r"(?:[元圆圓块塊](?:[零壹贰叁肆伍陆柒捌玖拾佰仟角分厘毫]\s*)*)"
                r"|(?:[零壹贰叁肆伍陆柒捌玖拾佰仟万亿兆]\s*)+[角分厘毫]"
                r"|[0-9０-９]+(?:\s*[,，]\s*[0-9０-９]{3})*"
                r"(?:\s*[,，\.．]\s?[0-9０-９]{1,3})?"
                r"(?=\s*[元圆圓块塊])"
                r")"
                r"(?:整)?"
            ),
            group=1,
            description="Standalone Chinese uppercase amounts without keywords",
        ),
        RegexPattern(
            label="amount",
            expression=(
                r"("  # capture the full RMB phrase with words
                r"(?:RMB|Renminbi)\s+"
                r"(?:"
                r"One|Two|Three|Four|Five|Six|Seven|Eight|Nine|Ten|Eleven|Twelve|Thirteen|Fourteen|Fifteen|Sixteen|Seventeen|Eighteen|Nineteen|Twenty|Thirty|Forty|Fifty|Sixty|Seventy|Eighty|Ninety|Hundred|Thousand|Million|Billion|Trillion|and|Only|-|\s"
                r")+"
                r")"
            ),
            group=1,
            description="RMB amounts spelled out in English words (e.g. 'Renminbi Eight Hundred Thousand Only')",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="percentage",
            expression=(
                r"(?<![\d０-９])"
                r"("
                r"[0-9０-９]+(?:[\.．][0-9０-９]+)?"
                r"|"
                r"[\.．][0-9０-９]+"
                r")"
                r"\s*[％%]"
            ),
            group=1,
            description="Numeric percentages retaining the percent sign",
        ),
        # Date patterns - comprehensive Chinese and English formats
        RegexPattern(
            label="date",
            expression=(
                # YYYY-MM-DD, YYYY/MM/DD, YYYY.MM.DD with optional separators
                r"\b(?:20\d{2}|19\d{2})[-/.\s](?:0?[1-9]|1[0-2])[-/.\s](?:0?[1-9]|[12]\d|3[01])\b"
            ),
            description="ISO date format YYYY-MM-DD",
        ),
        RegexPattern(
            label="date",
            expression=(
                # DD-MM-YYYY, DD/MM/YYYY, DD.MM.YYYY
                r"\b(?:0?[1-9]|[12]\d|3[01])[-/.\s](?:0?[1-9]|1[0-2])[-/.\s](?:20\d{2}|19\d{2})\b"
            ),
            description="European date format DD-MM-YYYY",
        ),
        RegexPattern(
            label="date",
            expression=(
                # MM-DD-YYYY, MM/DD/YYYY, MM.DD.YYYY (American format)
                r"\b(?:0?[1-9]|1[0-2])[-/.\s](?:0?[1-9]|[12]\d|3[01])[-/.\s](?:20\d{2}|19\d{2})\b"
            ),
            description="American date format MM-DD-YYYY",
        ),
        RegexPattern(
            label="date",
            expression=(
                # Chinese format: 2024年10月27日
                r"(?:20\d{2}|19\d{2})年(?:0?[1-9]|1[0-2])月(?:0?[1-9]|[12]\d|3[01])日"
            ),
            description="Chinese date format YYYY年MM月DD日",
        ),
        RegexPattern(
            label="date",
            expression=(
                # Partial Chinese format: 2024年10月 (without day)
                r"(?:20\d{2}|19\d{2})年(?:0?[1-9]|1[0-2])月"
            ),
            description="Chinese date format YYYY年MM月",
        ),
        RegexPattern(
            label="date",
            expression=(
                # English month names: October 27, 2024 or 27 October 2024
                r"\b(?:(?:0?[1-9]|[12]\d|3[01])\s+)?(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|"
                r"Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)"
                r"\s+(?:0?[1-9]|[12]\d|3[01])?,?\s+(?:20\d{2}|19\d{2})\b"
            ),
            description="English date with month name",
            flags=re.IGNORECASE,
        ),
        RegexPattern(
            label="date",
            expression=(
                # Compact format: YYYYMMDD
                r"\b(?:20\d{2}|19\d{2})(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\b"
            ),
            description="Compact date format YYYYMMDD",
        ),
        # Address & organisation --------------------------------------------
        # Note: Address detection is handled by LLM for better accuracy with multi-line addresses
        RegexPattern(
            label="address",
            expression=r"(?:地址|住址|registered address|address|所在地|contact address|联系地址)[：:]+\s*([^\n：:，。；;]{8,})",
            group=1,
            description="Single-line address following keywords with explicit colon",
        ),
        RegexPattern(
            label="address",
            expression=r"(?:地址|住址|registered address|address|所在地|contact address|联系地址)[：:]+\s*([\s\S]{10,200}?)(?=(?:\n|$)(?:Contact|联系人|电话|TEL|Phone|$))",
            group=1,
            description="Multi-line address block ending before contact information",
        ),

        RegexPattern(
            label="person_name",
            expression=(
                r"(?:姓名|名字|联系人|负责人|签字人|Contact Person|Employee Name)"
                r"[：:]?\s*"  # allow optional delimiter
                r"("  # capture name in either Chinese or Latin script
                r"[\u4e00-\u9fa5]{2,4}(?=(?:\s*[（(]|[^\u4e00-\u9fa5]|$))"  # Chinese name followed by non-Chinese char/annotation/end
                r"|"  # or Latin-based name with optional spaces
                r"[A-Za-z][A-Za-z\-']*(?:\s+[A-Za-z][A-Za-z\-']*)*(?=(?:\s*[（(]|[^A-Za-z\-']|$))"
                r")"
                r"(?:\s*[（(].*)?"  # allow trailing annotations without capturing
            ),
            group=1,
            description="Person names with keyword",
        ),
        RegexPattern(
            label="person_name",
            expression=(
                r"(?<![\w-])"
                r"(?:Mr\.|Mrs\.|Ms\.|Mx\.|Dr\.|Prof\.|Sir|Madam)\s+"
                r"([A-Z][a-z]*(?:[-'][A-Za-z]+)*(?:\s+[A-Z][a-z]*(?:[-'][A-Za-z]+)*){0,3})"
                r"(?![\w-])"
            ),
            group=1,
            description="Honorific followed by Western name",
        ),

        # Wallet addresses --------------------------------------------
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:0x[a-fA-F0-9]{40})\b",
            description="Ethereum address (0x + 40 hex chars)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:[13][a-km-zA-HJ-NP-Z1-9]{25,34})\b",
            description="Bitcoin P2PKH/P2SH address (Base58, starts with 1 or 3)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:bc1[a-z0-9]{39,59})\b",
            description="Bitcoin Bech32 address (starts with bc1)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:T[A-Za-z1-9]{33})\b",
            description="TRON address (starts with T, 34 chars)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:r[a-km-zA-HJ-NP-Z1-9]{32,34})\b",
            description="Ripple (XRP) address (Base58, starts with r, typically 33-34 chars)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:L[a-km-zA-HJ-NP-Z1-9]{26,33})\b",
            description="Litecoin address (starts with L)",
        ),
        RegexPattern(
            label="wallet_address",
            expression=r"\b(?:bnb1[a-z0-9]{38})\b",
            description="Binance Chain address (starts with bnb1)",
        ),
    ]


class RegexEntityExtractor:
    """Rule-based entity extractor with curated regex patterns."""

    def __init__(
            self,
            patterns: Optional[Iterable[RegexPattern]] = None,
            include_default_patterns: bool = True,
    ) -> None:
        base_patterns: List[RegexPattern] = []
        if include_default_patterns:
            base_patterns.extend(_default_regex_patterns())
        if patterns:
            base_patterns.extend(patterns)

        # Compile patterns upfront for speed.
        self._compiled_patterns: List[Tuple[RegexPattern, re.Pattern[str]]] = []
        for pattern in base_patterns:
            try:
                label, compiled = pattern.compile()
                self._compiled_patterns.append((pattern, compiled))
            except re.error as exc:  # pragma: no cover - defensive logging
                logger.warning("Invalid regex pattern %s skipped: %s", pattern.label, exc)

    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        if not text:
            return []

        entities: List[Dict[str, Any]] = []
        seen: set[Tuple[int, int, str]] = set()

        for pattern_cfg, compiled in self._compiled_patterns:
            try:
                for match in compiled.finditer(text):
                    try:
                        raw_text = match.group(pattern_cfg.group)
                        start = match.start(pattern_cfg.group)
                        end = match.end(pattern_cfg.group)
                    except IndexError:
                        # logger.debug(
                        #     "Pattern %s produced no group %s", pattern_cfg.label, pattern_cfg.group
                        # )
                        continue

                    if not raw_text:
                        continue

                    left_trim = len(raw_text) - len(raw_text.lstrip())
                    right_trim = len(raw_text) - len(raw_text.rstrip())
                    entity_text = raw_text.strip()
                    start += left_trim
                    end -= right_trim

                    if not entity_text or end <= start:
                        continue

                    if pattern_cfg.label == "address":
                        for keyword in ADDRESS_TRIM_KEYWORDS:
                            idx = entity_text.find(keyword)
                            if idx > 0:
                                entity_text = entity_text[:idx].rstrip()
                                break
                        entity_text = entity_text.rstrip("，。,；;")
                    elif pattern_cfg.label == "url":
                        entity_text, trimmed_chars = self._normalise_url(entity_text)
                        if not entity_text:
                            continue
                        end -= trimmed_chars
                        if end <= start:
                            continue

                    key = (start, end, entity_text)
                    # 添加结构化日志
                    # logger.debug(
                    #     "regex.entity",
                    #     extra={
                    #         "payload": {
                    #             "label": pattern_cfg.label,
                    #             "text": entity_text,
                    #             "start": start,
                    #             "end": end,
                    #             "confidence": pattern_cfg.confidence,
                    #             "pattern": pattern_cfg.expression,
                    #         }
                    #     },
                    # )
                    if key in seen:
                        continue

                    seen.add(key)
                    entities.append(
                        {
                            "text": entity_text,
                            "label": pattern_cfg.label,
                            "start": start,
                            "end": end,
                            "confidence": pattern_cfg.confidence,
                            "detected_by": f"regex:{pattern_cfg.label}",
                            "pattern": pattern_cfg.expression,
                        }
                    )
            except Exception as exc:  # pragma: no cover - defensive logging
                logger.warning("Regex extractor failed for %s: %s", pattern_cfg.label, exc)

        entities.sort(key=lambda item: item["start"])
        # logger.debug("Regex extractor found %d entities", len(entities))
        return entities

    def _normalise_url(self, value: str) -> Tuple[str, int]:
        """
        Trim trailing punctuation commonly attached to URLs in prose.

        Returns:
            A tuple of (cleaned_url, trimmed_chars_from_end).
        """
        if not value:
            return "", 0

        cleaned = value.rstrip(").,;:!?\"'>")
        trimmed = len(value) - len(cleaned)
        return cleaned, trimmed


# ---------------------------------------------------------------------------
# LLM extraction
# ---------------------------------------------------------------------------
DEFAULT_PROMPT_TEMPLATE = """
你是文档安全分析助手。任务：只提取文本中真实存在的敏感信息片段，并为每个片段标注最合适的类型。

【禁止提取】
1. 没有真实取值的字段名、列标题、提示语或占位符，以及仅描述字段类别的列表；凡是单独出现或出现在“包括…等信息”里的 “NRIC numbers”“手机号码”“bank account numbers”等纯标签都要忽略，只有当标签后紧跟真实内容时才提取。
2. 普通常用的金融/法律/行业术语（如“借款人”“到期日”“hash rate loan”）。
3. 公开指标或性能数据（统计、百分比、Hashrate 等）。
4. 完全由 ****、XXXX、——、空格等符号构成的脱敏内容或任何占位符。
5. 不要提取：姓名、身份证号码、护照号码、手机号码、电子邮箱、住址、银行账号这些名词信息
6. 不要提取：names, NRIC numbers, passport numbers, mobile numbers, email addresses, residential addresses, bank account numbers 这些名词信息

【必须提取的敏感类型】
以下类别仅在出现真实取值时才提取；单独的类别名称仍属于禁止项:
1. 个人身份与联系方式：姓名、各类证件号、电话/手机号/传真、电子邮箱。
2. 地址与定位：住址、办公地址、邮编、GPS 或经纬度（中英文均可）。
3. 财务账户与金额：银行卡号、账户号、交易流水号、虚拟货币钱包地址、货币代码（SGD/RMB/USD 等），具体金额（含数字或英文/中文大写金额，如“Renminbi Eight Hundred Thousand Only”“人民币捌拾万元整”）。
4. 密码与访问凭证：密码、口令、验证码、API Key、Access Token。
5. 序列号与字母数字编码：设备序列号、合同编号、资产编号、混合字母数字代码。
6. 系统与设备标识：服务器/主机名、域名、MAC、IMEI/IMSI、UUID、机器码等。
7. 交易/合同相关日期：签署、支付、到期等真实事件日期（只提日期值，不要字段标签）。
8. 项目或实体的敏感名称：非常见的项目/组织/代号，以及涉及企业/法人的公司名称。(e.g. Northbridge Fintech Pte Ltd)
9. 公章/印章信息：章面文字、盖章实体名称。
10. 其他不常见的 PII：SNS 账号、密码提示问题或任何未列明的敏感识别信息。

【脱敏值与多字段处理】
- 同一句或同一行包含多个字段时，每个字段单独输出 JSON 对象，不要合并不同类别。例如 “Contact: 王**，电话 138****5678” 需返回两条记录，分别对应姓名和电话。
- 如果文本含部分脱敏信息（如“王**”“138****5678”“S12*****Z”），返回仍能辨识的真实部分。例如 “** (Daniel Tan)” 输出 “Daniel Tan”，"“手机：138****5678” 输出 “138****5678”。


【输出格式】
- 返回 JSON 数组。每个对象包含：
  - "text": 原文中需要脱敏的实际字符
  - "label": 上述最匹配的敏感类型
- 只返回敏感字符, 不要添加引号、括号、星号等额外符号.
- 未发现敏感信息时返回 []

待处理文本：
{text}
"""


class LLMEntityExtractor:
    """Entity extractor backed by a configurable LLM endpoint.

    The extractor is intentionally defensive: if the environment is not
    configured it simply returns an empty result and logs a warning.
    """

    def __init__(
            self,
            *,
            endpoint: Optional[str] = None,
            api_key: Optional[str] = None,
            model: Optional[str] = None,
            provider: Optional[str] = None,
            prompt_template: Optional[str] = None,
            timeout: Optional[float] = None,
            temperature: Optional[float] = None,
            extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        env = os.getenv
        self.provider = (provider or env("MASKING_LLM_PROVIDER", "http")).lower()
        default_endpoint = "https://api.openai.com/v1/chat/completions"
        self.endpoint = endpoint or env("MASKING_LLM_ENDPOINT") or (
            default_endpoint if self.provider == "openai" else None
        )
        self.api_key = api_key or env("MASKING_LLM_API_KEY")
        self.model = model or env("MASKING_LLM_MODEL")
        self.prompt_template = prompt_template or env("MASKING_LLM_PROMPT", DEFAULT_PROMPT_TEMPLATE)
        self.timeout = timeout or float(env("MASKING_LLM_TIMEOUT", "30"))
        self.temperature = temperature if temperature is not None else float(env("MASKING_LLM_TEMPERATURE", "0"))
        self.extra_headers = extra_headers or {}
        self.max_workers = int(env("MASKING_LLM_MAX_WORKERS", "4"))
        self.label_options = LABEL_OPTIONS

        self._enabled = bool(self.model and self.endpoint)
        if not self._enabled:
            logger.info(
                "LLM extractor disabled (provider=%s, model=%s, endpoint=%s)",
                self.provider,
                self.model,
                self.endpoint,
            )
        self._client: Optional[httpx.Client] = httpx.Client(timeout=self.timeout) if self._enabled else None

    # Public API -------------------------------------------------------------

    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        if not text or not text.strip():
            return []
        if not self._enabled:
            # logger.debug("LLM extractor skipped because it is disabled")
            return []

        entities: List[Dict[str, Any]] = []
        used_spans: set[Tuple[int, int, str]] = set()
        segments = self._split_text(text)

        if not segments:
            return []

        with ThreadPoolExecutor(max_workers=max(1, self.max_workers)) as executor:
            future_to_segment = {
                executor.submit(self._extract_from_segment, idx, segment, offset): (segment, offset)
                for idx, (segment, offset) in enumerate(segments, start=1)
            }

            for future in as_completed(future_to_segment):
                segment, offset = future_to_segment[future]
                try:
                    segment_entities = future.result()
                except Exception as exc:  # pragma: no cover - defensive log
                    logger.warning("LLM extractor segment failed: %s", exc)
                    continue

                for entity in segment_entities:
                    normalized = self._normalise_llm_entity(entity, segment, offset)
                    if not normalized:
                        continue
                    key = (normalized["start"], normalized["end"], normalized["text"])
                    if key in used_spans:
                        continue
                    used_spans.add(key)
                    entities.append(normalized)

        entities.sort(key=lambda item: item["start"])
        # logger.debug("LLM extractor found %d entities", len(entities))
        return entities

    def extract_entities_for_blocks(
            self, blocks: Sequence[Tuple[str, str]]
    ) -> Dict[str, List[Dict[str, Any]]]:
        if not blocks or not self._enabled:
            return {}

        block_groups = self._split_blocks(blocks)
        results: Dict[str, List[Dict[str, Any]]] = {}

        with ThreadPoolExecutor(max_workers=max(1, self.max_workers)) as executor:
            future_to_group = {
                executor.submit(self._extract_from_block_group, idx, group): group
                for idx, group in enumerate(block_groups, start=1)
            }

            for future in as_completed(future_to_group):
                group = future_to_group[future]
                try:
                    group_entities = future.result()
                except Exception as exc:  # pragma: no cover - defensive log
                    logger.warning("LLM extractor block group failed: %s", exc)
                    continue

                for entity in group_entities:
                    block_id = entity.get("block_id")
                    if not block_id:
                        continue
                    results.setdefault(block_id, []).append(entity)

        return results

    def _extract_from_segment(
            self,
            segment_index: int,
            segment: str,
            offset: int,
    ) -> List[Dict[str, Any]]:
        segment = segment.strip()
        if not segment:
            return []

        # logger.debug(
        #     "LLM extractor processing segment (provider=%s, model=%s, length=%d)",
        #     self.provider,
        #     self.model,
        #     len(segment),
        # )

        prompt = self.prompt_template.format(
            text=segment,
            segment_id=f"segment_{segment_index}",
            label_options=", ".join(self.label_options),
        )
        llm_entities = self._call_llm(prompt)
        # if llm_entities:
        #     logger.debug("LLM segment %s returned: %s", segment_index, llm_entities)
        # if not llm_entities:
        #     logger.debug("LLM extractor returned no entities for segment")
        return llm_entities

    # Internal helpers ------------------------------------------------------

    def _split_text(self, text: str) -> List[Tuple[str, int]]:
        segments: List[Tuple[str, int]] = []
        idx = 0
        length = len(text)
        max_len = self.max_segment_chars
        overlap = self.segment_overlap

        while idx < length:
            end = min(idx + max_len, length)
            segment = text[idx:end]
            segments.append((segment, idx))
            if end >= length:
                break
            idx = end - overlap
            if idx < 0:
                idx = 0
            if idx >= end:
                # safeguard to prevent infinite loop when overlap is zero
                idx = end

        return segments

    def _split_blocks(
            self, blocks: Sequence[Tuple[str, str]]
    ) -> List[List[Tuple[str, str]]]:
        groups: List[List[Tuple[str, str]]] = []
        current: List[Tuple[str, str]] = []
        current_len = 0

        for block_id, text in blocks:
            if not text:
                continue
            text_len = len(text)
            if current and current_len + text_len > self.max_segment_chars:
                groups.append(current)
                current = []
                current_len = 0
            current.append((block_id, text))
            current_len += text_len

        if current:
            groups.append(current)

        return groups

    def _extract_from_block_group(
            self,
            group_index: int,
            group: List[Tuple[str, str]],
    ) -> List[Dict[str, Any]]:
        group_text, block_ranges = self._prepare_group_text(group)

        prompt = DEFAULT_PROMPT_TEMPLATE.format(
            label_options=", ".join(self.label_options),
            segment_id=f"group_{group_index}",
            text=group_text,
        )
        # logger.debug("LLM prompt for group %s: %s", group_index, prompt)
        # logger.debug(
        #     "LLM extractor processing block group %s with %d blocks",
        #     group_index,
        #     len(group),
        # )

        raw_entities = self._call_llm(prompt)
        if not raw_entities:
            return []

        group_used_spans: List[Tuple[int, int]] = []
        group_results: List[Dict[str, Any]] = []

        for entity in raw_entities:
            text = str(entity.get("text", "")).strip()
            if not text:
                continue

            label = str(entity.get("label", "") or "other").strip() or "other"
            confidence = float(entity.get("confidence", 0.7))

            start_hint = entity.get("start")
            if isinstance(start_hint, (int, float)):
                start_hint = int(start_hint)
            else:
                start_hint = None

            span = self._determine_span(
                group_text,
                text,
                start_hint,
                group_used_spans,
            )

            if span is None:
                # logger.debug(
                #     "Unable to locate LLM entity '%s' within group %s", text, group_index
                # )
                continue
            # logger.debug(
            #     "LLM entity '%s' mapped to span %s in group %s", text, span, group_index
            # )

            start, end = span
            block_range = self._locate_block_range(block_ranges, start, end)
            if not block_range:
                # logger.debug(
                #     "Unable to map entity '%s' to block (group %s)", text, group_index
                # )
                continue

            start_in_block = start - block_range["start"]
            if start_in_block < 0:
                # logger.debug(
                #     "Span %s-%s starts before block %s", start, end, block_range["block_id"]
                # )
                continue
            group_results.append(
                {
                    "block_id": block_range["block_id"],
                    "text": text,
                    "label": label,
                    "start": start,
                    "end": end,
                    "confidence": confidence,
                    "detected_by": f"llm:{self.provider}",
                }
            )

        return group_results

    def _prepare_group_text(
            self, group: List[Tuple[str, str]]
    ) -> Tuple[str, List[Dict[str, Any]]]:
        parts: List[str] = []
        block_ranges: List[Dict[str, Any]] = []
        cursor = 0

        for block_id, block_text in group:
            text = block_text or ""
            parts.append(text)
            block_ranges.append(
                {
                    "block_id": block_id,
                    "start": cursor,
                    "end": cursor + len(text),
                    "text": text,
                }
            )
            cursor += len(text)

        return "".join(parts), block_ranges

    def _determine_span(
            self,
            group_text: str,
            text: str,
            start_hint: Optional[int],
            used_spans: List[Tuple[int, int]],
    ) -> Optional[Tuple[int, int]]:
        length = len(text)
        if start_hint is not None and 0 <= start_hint < len(group_text):
            end_hint = start_hint + length
            if group_text[start_hint:end_hint] == text and not self._span_overlaps(
                    start_hint, end_hint, used_spans
            ):
                span = (start_hint, end_hint)
                used_spans.append(span)
                return span

        start = self._find_non_overlapping_span(group_text, text, used_spans)
        if start is not None:
            span = (start, start + length)
            used_spans.append(span)
            return span

        optional_span = self._find_with_optional_whitespace(group_text, text, used_spans)
        if optional_span is not None:
            used_spans.append(optional_span)
            return optional_span

        return None

    def _find_non_overlapping_span(
            self,
            group_text: str,
            text: str,
            used_spans: List[Tuple[int, int]],
    ) -> Optional[int]:
        if not text:
            return None

        search_start = 0
        length = len(text)
        while True:
            start = group_text.find(text, search_start)
            if start == -1:
                return None
            end = start + length
            if not self._span_overlaps(start, end, used_spans):
                return start
            search_start = start + 1

    def _find_with_optional_whitespace(
            self,
            group_text: str,
            text: str,
            used_spans: List[Tuple[int, int]],
    ) -> Optional[Tuple[int, int]]:
        cleaned = text.strip()
        if not cleaned:
            return None

        pattern = ''.join(re.escape(ch) + r'\s*' for ch in cleaned)
        try:
            regex = re.compile(pattern)
        except re.error:
            return None

        for match in regex.finditer(group_text):
            start, end = match.start(), match.end()
            while end > start and group_text[end - 1].isspace():
                end -= 1
            if not self._span_overlaps(start, end, used_spans):
                return start, end
        return None

    def _span_overlaps(
            self,
            start: int,
            end: int,
            used_spans: List[Tuple[int, int]],
    ) -> bool:
        return any(not (end <= s or start >= e) for s, e in used_spans)

    def _locate_block_range(
            self,
            block_ranges: List[Dict[str, Any]],
            start: int,
            end: int,
    ) -> Optional[Dict[str, Any]]:
        for block_range in block_ranges:
            if block_range["start"] <= start < block_range["end"]:
                return block_range
        return None

    def _call_llm(self, prompt: str) -> List[Dict[str, Any]]:
        try:
            return self._call_http_endpoint(prompt)
        except Exception as exc:  # pragma: no cover - defensive
            logger.warning("LLM call failed: %s", exc)
            raise exc
            # return []

    def _call_http_endpoint(self, prompt: str) -> List[Dict[str, Any]]:
        if not self.endpoint:
            # logger.debug("HTTP LLM endpoint not configured")
            return []
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        headers.update(self.extra_headers)

        payload: Dict[str, Any] = {
            "model": self.model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": self.temperature,
        }

        client = self._client or httpx.Client(timeout=self.timeout)
        close_after = client is not self._client

        try:
            response = client.post(self.endpoint, headers=headers, json=payload)
            response.raise_for_status()
            data = response.json()
        finally:
            if close_after:
                client.close()

        # logger.debug(
        #     "LLM raw response (provider=%s, model=%s): %s",
        #     self.provider,
        #     self.model,
        #     data,
        # )

        return self._parse_response_payload(data)

    # Response parsing ------------------------------------------------------

    def _parse_response_payload(self, data: Any) -> List[Dict[str, Any]]:
        """Handle multiple possible response structures."""

        if isinstance(data, dict):
            if "entities" in data and isinstance(data["entities"], list):
                return [self._ensure_entity_dict(item) for item in data["entities"]]

            if "choices" in data:
                choice = data["choices"][0]
                content = (
                        choice.get("message", {}).get("content")
                        or choice.get("text")
                        or ""
                )
                return self._parse_response_content(content)

        if isinstance(data, list):
            return [self._ensure_entity_dict(item) for item in data]

        # logger.debug("Unexpected LLM response payload: %s", data)
        return []

    def _parse_response_content(self, content: str) -> List[Dict[str, Any]]:
        if not content:
            return []

        cleaned = self._strip_code_fences(content)
        try:
            parsed = json.loads(cleaned)
        except json.JSONDecodeError:
            # logger.debug("LLM content is not valid JSON: %s", content)
            return []

        return self._parse_response_payload(parsed)

    def _strip_code_fences(self, content: str) -> str:
        cleaned = content.strip()
        if cleaned.startswith("```"):
            first_newline = cleaned.find("\n")
            if first_newline != -1:
                cleaned = cleaned[first_newline + 1:]
            if cleaned.endswith("```"):
                cleaned = cleaned[:-3]
        return cleaned.strip()

    def _ensure_entity_dict(self, item: Any) -> Dict[str, Any]:
        if isinstance(item, dict):
            return item
        return {"text": str(item)}

    def _normalise_llm_entity(
            self,
            entity: Dict[str, Any],
            segment: str,
            offset: int,
    ) -> List[Dict[str, Any]]:  # 修改返回类型为 List

        # 初始化结果列表
        normalized_entities = []

        text = str(entity.get("text", "")).strip()
        if not text:
            return []

        label = str(entity.get("label", entity.get("type", "")) or "llm_entity")
        start = entity.get("start")
        end = entity.get("end")
        confidence = float(entity.get("confidence", 0.7))
        detected_by = f"llm:{self.provider}"

        # 情况 1: LLM 返回了明确的索引位置 (通常较少见，或是特定 prompt 要求)
        # 如果 LLM 指定了位置，我们假定它指的是唯一的特定实例，直接返回该实例
        if isinstance(start, int) and isinstance(end, int) and 0 <= start < end <= len(segment):
            final_text = segment[start:end]
            absolute_start = offset + start
            absolute_end = offset + end

            # 单独处理这一个明确指定的实体
            processed_entity = self._construct_entity_dict(
                text=final_text,
                label=label,
                start=absolute_start,
                end=absolute_end,
                confidence=confidence,
                detected_by=detected_by
            )
            if processed_entity:
                normalized_entities.append(processed_entity)

        # 情况 2: LLM 未返回索引，需要在段落中查找所有出现的位置
        else:
            # 调用新的 _locate_text_in_segment，它现在返回 List[Tuple[int, str]]
            located_matches = self._locate_text_in_segment(segment, text)
            # logger.debug(f"_normalise_llm_entity located_matches: \n{located_matches}\n")

            if not located_matches:
                # logger.debug("Could not align LLM entity '%s' within segment", text)
                return []

            # 遍历所有找到的匹配项
            for relative_start, matched_text in located_matches:
                absolute_start = offset + relative_start
                absolute_end = absolute_start + len(matched_text)

                # 为每个匹配项构造实体字典
                processed_entity = self._construct_entity_dict(
                    text=matched_text,
                    label=label,
                    start=absolute_start,
                    end=absolute_end,
                    confidence=confidence,
                    detected_by=detected_by
                )

                if processed_entity:
                    normalized_entities.append(processed_entity)

        return normalized_entities

    def _construct_entity_dict(
            self,
            text: str,
            label: str,
            start: int,
            end: int,
            confidence: float,
            detected_by: str
    ) -> Optional[Dict[str, Any]]:
        """
        辅助方法：用于应用金额清洗逻辑并构造最终字典。
        避免在循环中重复编写相同的逻辑。
        """
        current_text = text
        current_start = start
        current_end = end

        # 处理金额类型的清洗逻辑
        if label == "amount":
            refined = self._refine_amount_text(current_text)
            if refined:
                rel_start, rel_end = refined
                if rel_start >= 0 and rel_end > rel_start:
                    # 调整绝对位置
                    current_start += rel_start
                    # 截取清洗后的文本
                    current_text = current_text[rel_start:rel_end]
                    # 重新计算结束位置 (或者使用 absolute_start + len(new_text))
                    current_end = current_start + len(current_text)

        return {
            "text": current_text,
            "label": label,
            "start": current_start,
            "end": current_end,
            "confidence": confidence,
            "detected_by": detected_by,
        }

    def _locate_text_in_segment(self, segment: str, text: str) -> List[Tuple[int, str]]:
        matches = []

        # 1. 查找所有原始 text 的位置
        if text:  # 防止 text 为空导致死循环
            start = 0
            while True:
                idx = segment.find(text, start)
                if idx == -1:
                    break
                matches.append((idx, text))
                # 移动到当前匹配文本之后继续查找
                start = idx + len(text)

        # 2. 查找所有变体的位置
        for variant in self._generate_text_variants(text):
            if not variant:
                continue

            # 避免重复搜索（如果变体和原文本完全一样，前面已经找过了）
            if variant == text:
                continue

            start = 0
            while True:
                idx = segment.find(variant, start)
                if idx == -1:
                    break

                matches.append((idx, variant))
                # logger.debug(
                #     "Aligned LLM entity variant '%s' for original '%s' at index %d",
                #     variant, text, idx
                # )
                # 移动到当前匹配变体之后继续查找
                start = idx + len(variant)

        # 3. 按在 segment 中出现的起始位置排序
        matches.sort(key=lambda x: x[0])

        return matches

    def _refine_amount_text(self, text: str) -> Optional[Tuple[int, int]]:
        if not text:
            return None

        numeric_pattern = re.compile(
            r"[0-9０-９]+(?:[,，][0-9０-９]{3})*(?:[\.．][0-9０-９]+)?"
            r"|[\.．][0-9０-９]+"
        )
        match = numeric_pattern.search(text)
        if not match:
            return None

        start, end = match.start(), match.end()

        # Trim trailing punctuation inside the match, e.g. commas or parentheses.
        while end > start and text[end - 1] in "，,。．.）)；;":
            end -= 1
        return (start, end) if end > start else None

    def _generate_text_variants(self, text: str) -> List[str]:
        variants: set[str] = {text}
        for index, char in enumerate(text):
            replacements = PUNCTUATION_VARIANTS.get(char)
            if not replacements:
                continue
            current_variants = list(variants)
            for variant in current_variants:
                for repl in replacements:
                    new_variant = variant[:index] + repl + variant[index + 1:]
                    variants.add(new_variant)

        variants.discard(text)
        return list(variants)


# ---------------------------------------------------------------------------
# Combined extractor
# ---------------------------------------------------------------------------


class CombinedEntityExtractor:
    """Aggregate extractor combining regex and optional LLM results."""

    def __init__(
            self,
            regex_extractor: Optional[RegexEntityExtractor] = None,
            llm_extractor: Optional[LLMEntityExtractor] = None,
    ) -> None:
        self.regex_extractor = regex_extractor or RegexEntityExtractor()
        self.llm_extractor = llm_extractor or LLMEntityExtractor()
        self._llm_log_enabled = os.getenv("MASKING_LLM_ENTITY_LOG", "1").lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        self._llm_log_dir = Path(os.getenv("MASKING_LLM_ENTITY_LOG_DIR", "logs/llm_entities"))

    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        regex_entities = self.regex_extractor.extract_entities(text)
        llm_entities = self.llm_extractor.extract_entities(text)

        merged = self._merge_entities(regex_entities, llm_entities)
        return merged

    def extract_entities_for_blocks(
            self,
            blocks: Sequence[Tuple[str, str]],
    ) -> Dict[str, List[Dict[str, Any]]]:
        if not blocks:
            return {}

        block_map = {block_id: text for block_id, text in blocks}
        results: Dict[str, List[Dict[str, Any]]] = {
            block_id: [] for block_id, _ in blocks
        }
        llm_log_records: List[Dict[str, Any]] = []

        # Regex extraction per block (轻量且定位准确)
        for block_id, text in blocks:
            regex_entities = self.regex_extractor.extract_entities(text)
            results[block_id].extend(regex_entities)

        # LLM extraction batched
        llm_entities_map = self.llm_extractor.extract_entities_for_blocks(blocks)

        for block_id, entities in llm_entities_map.items():
            block_text = block_map.get(block_id, "")
            if not block_text:
                continue

            llm_spans: List[Dict[str, Any]] = []
            used_ranges = {
                (entity["start"], entity["end"])
                for entity in results.get(block_id, [])
                if isinstance(entity.get("start"), int) and isinstance(entity.get("end"), int)
            }

            for entity in entities:
                text = str(entity.get("text", "")).strip()
                if not text:
                    continue
                label = str(entity.get("label", "llm_entity") or "llm_entity")
                confidence = float(entity.get("confidence", 0.7))

                start = entity.get("start")
                end = entity.get("end")

                if isinstance(start, int) and isinstance(end, int):
                    used_ranges.add((start, end))
                    span = {
                        "text": block_text[start:end],
                        "label": label,
                        "start": start,
                        "end": end,
                        "confidence": confidence,
                        "detected_by": f"llm:{self.llm_extractor.provider}",
                    }
                    results[block_id].append(span)
                    llm_spans.append(span)
                    continue

                alignment = self._align_entity_in_block(block_text, text, used_ranges)
                if not alignment:
                    # logger.debug("Unable to align LLM entity '%s' in block %s", text, block_id)
                    continue
                start, end = alignment
                used_ranges.add((start, end))
                span = {
                    "text": block_text[start:end],
                    "label": label,
                    "start": start,
                    "end": end,
                    "confidence": confidence,
                    "detected_by": f"llm:{self.llm_extractor.provider}",
                }
                results[block_id].append(span)
                llm_spans.append(span)

            if llm_spans:
                logger.info(
                    "llm.entities",
                    extra={
                        "payload": {
                            "block_id": block_id,
                            "provider": self.llm_extractor.provider,
                            "spans": llm_spans,
                        }
                    },
                )
                llm_log_records.append(
                    {
                        "block_id": block_id,
                        "provider": self.llm_extractor.provider,
                        "spans": llm_spans,
                    }
                )

        self._write_llm_entity_log(llm_log_records)

        for block_id, entities in results.items():
            if not entities:
                continue
            unique_entities: List[Dict[str, Any]] = []
            seen_keys: set[Tuple[int, int, str, str]] = set()
            for entity in sorted(entities, key=lambda e: e['start']):
                key = (
                    int(entity['start']),
                    int(entity['end']),
                    entity['text'],
                    entity['label'],
                )
                if key in seen_keys:
                    continue
                seen_keys.add(key)
                unique_entities.append(entity)
            results[block_id] = unique_entities

        return results

    def _merge_entities(
            self,
            regex_entities: Sequence[Dict[str, Any]],
            llm_entities: Sequence[Dict[str, Any]],
    ) -> List[Dict[str, Any]]:
        combined: List[Dict[str, Any]] = []
        seen: set[Tuple[int, int, str]] = set()

        for entity in list(regex_entities) + list(llm_entities):
            key = (entity.get("start", -1), entity.get("end", -1), entity.get("text", ""))
            if key in seen:
                continue
            seen.add(key)
            combined.append(entity)

        combined.sort(key=lambda item: item.get("start", 0))
        # logger.debug(
        #     "Combined extractor returning %d entities (regex=%d, llm=%d)",
        #     len(combined),
        #     len(regex_entities),
        #     len(llm_entities),
        # )
        return combined

    def _align_entity_in_block(
            self,
            block_text: str,
            entity_text: str,
            used_ranges: set[Tuple[int, int]],
    ) -> Optional[Tuple[int, int]]:
        if not entity_text:
            return None

        candidates: List[str] = []
        refined = self._refine_entity_text(entity_text)
        if refined and refined != entity_text:
            candidates.append(refined)
        candidates.append(entity_text)

        for candidate in candidates:
            search_start = 0
            while True:
                start = block_text.find(candidate, search_start)
                if start == -1:
                    break
                end = start + len(candidate)
                overlap = any(not (end <= r_start or start >= r_end) for r_start, r_end in used_ranges)
                if not overlap:
                    return start, end
                search_start = start + 1

        # 尝试忽略空白符进行匹配，例如银行卡号存在空格的情况
        for candidate in candidates:
            match = self._match_with_optional_whitespace(block_text, candidate)
            if match:
                start, end = match
                overlap = any(not (end <= r_start or start >= r_end) for r_start, r_end in used_ranges)
                if not overlap:
                    return start, end

        return None

    def _refine_entity_text(self, text: str) -> str:
        cleaned = text.strip()
        if not cleaned:
            return cleaned

        separators = ["：", ":", "="]
        for sep in separators:
            if sep in cleaned:
                parts = [part.strip() for part in cleaned.split(sep) if part.strip()]
                if len(parts) >= 2:
                    cleaned = parts[-1]

        if cleaned.startswith("（") and "）" in cleaned:
            cleaned = cleaned[1: cleaned.index("）")]
        if cleaned.startswith("(") and ")" in cleaned:
            cleaned = cleaned[1: cleaned.index(")")]

        return cleaned.strip()

    def _match_with_optional_whitespace(self, block_text: str, candidate: str) -> Optional[Tuple[int, int]]:
        candidate = candidate.strip()
        if not candidate:
            return None

        pattern = ''.join(re.escape(ch) + r'\s*' for ch in candidate)
        match = re.search(pattern, block_text)
        if not match:
            return None

        start = match.start()
        end = match.end()
        while end > start and block_text[end - 1].isspace():
            end -= 1
        return start, end

    def _write_llm_entity_log(self, records: List[Dict[str, Any]]) -> None:
        if not self._llm_log_enabled or not records:
            return

        try:
            self._llm_log_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:  # pragma: no cover - defensive
            logger.warning("Unable to create LLM entity log directory %s: %s", self._llm_log_dir, exc)
            return

        timestamp = datetime.utcnow().strftime("%Y%m%dT%H%M%S_%f")
        file_path = self._llm_log_dir / f"llm_entities_{timestamp}.jsonl"
        header = {
            "timestamp": datetime.utcnow().isoformat(),
            "provider": self.llm_extractor.provider,
            "model": getattr(self.llm_extractor, "model", None),
            "max_segment_chars": getattr(self.llm_extractor, "max_segment_chars", None),
            "segment_overlap": getattr(self.llm_extractor, "segment_overlap", None),
        }

        try:
            with open(file_path, "w", encoding="utf-8") as handle:
                handle.write(json.dumps({"metadata": header}, ensure_ascii=False) + "\n")
                for record in records:
                    handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        except OSError as exc:  # pragma: no cover - defensive
            logger.warning("Unable to write LLM entity log %s: %s", file_path, exc)
            return

        logger.info("LLM entities logged to %s", file_path)

    def close(self) -> None:
        if self._client:
            try:
                self._client.close()
            finally:
                self._client = None

    def __del__(self) -> None:  # pragma: no cover - defensive cleanup
        try:
            self.close()
        except Exception:
            pass


__all__ = [
    "RegexPattern",
    "RegexEntityExtractor",
    "LLMEntityExtractor",
    "CombinedEntityExtractor",
]
