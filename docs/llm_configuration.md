# LLM Entity Extraction Configuration

## Environment Variables

Configure the LLM entity extractor by setting these environment variables in your `.env` file:

### Required Configuration

```bash
# LLM Endpoint (required)
MASKING_LLM_ENDPOINT=http://your-llm-endpoint/v1/chat/completions

# API Key (required if your endpoint requires authentication)
MASKING_LLM_API_KEY=your-api-key

# Model Name (required)
MASKING_LLM_MODEL=deepseek-chat
```

### Optional Configuration

```bash
# Provider type (default: "http")
# Options: "http", "openai"
MASKING_LLM_PROVIDER=http

# Temperature for LLM responses (default: 0)
# Range: 0.0 (deterministic) to 2.0 (very random)
# Recommended: 0 for consistent masking
MASKING_LLM_TEMPERATURE=0

# Request timeout in seconds (default: 30)
MASKING_LLM_TIMEOUT=30

# Maximum concurrent LLM workers (default: 4)
MASKING_LLM_MAX_WORKERS=4

# Maximum length for LLM processing (default: 4000)
# Text longer than this will be truncated
MASKING_LLM_MAX_LENGTH=4000

# Persist JSON logs for auditing (default: 0/disabled)
MASKING_LLM_ENTITY_LOG=0
MASKING_LLM_ENTITY_LOG_DIR=logs/llm_entities

# Custom prompt template (optional)
# If not set, uses the default prompt
MASKING_LLM_PROMPT="your custom prompt here"
```

### Removed Configuration

These parameters have been removed:

```bash
# REMOVED: Text segmentation parameters are no longer supported
# MASKING_LLM_MAX_SEGMENT=1200      # ❌ Removed
# MASKING_LLM_SEGMENT_OVERLAP=80    # ❌ Removed
```

The new implementation uses direct LLM calls without segmentation. Text is truncated at `MASKING_LLM_MAX_LENGTH` instead.

## Configuration for Concurrent Processing

```bash
# Block-level concurrency (default: 4)
# Number of document blocks to process in parallel
MASKING_CONCURRENT_BLOCKS=4
```

## Example `.env` Configuration

### For OpenAI-compatible endpoints (e.g., DeepSeek)

```bash
MASKING_LLM_ENDPOINT=https://api.deepseek.com/v1/chat/completions
MASKING_LLM_API_KEY=sk-your-deepseek-api-key
MASKING_LLM_MODEL=deepseek-chat
MASKING_LLM_PROVIDER=http
MASKING_LLM_TEMPERATURE=0
MASKING_LLM_TIMEOUT=30
MASKING_LLM_MAX_WORKERS=4
MASKING_LLM_MAX_LENGTH=4000
MASKING_CONCURRENT_BLOCKS=4
```

### For OpenAI

```bash
MASKING_LLM_ENDPOINT=https://api.openai.com/v1/chat/completions
MASKING_LLM_API_KEY=sk-your-openai-api-key
MASKING_LLM_MODEL=gpt-4
MASKING_LLM_PROVIDER=openai
MASKING_LLM_TEMPERATURE=0
```

### For Local/Self-hosted LLM

```bash
MASKING_LLM_ENDPOINT=http://localhost:8000/v1/chat/completions
MASKING_LLM_API_KEY=  # Leave empty if no auth required
MASKING_LLM_MODEL=your-model-name
MASKING_LLM_PROVIDER=http
MASKING_LLM_TEMPERATURE=0
```

## Temperature Recommendations

- **0**: Most deterministic, consistent results (recommended for production)
- **0.3**: Slightly more varied while still reliable
- **0.7**: More creative, less consistent
- **1.0+**: Very random, not recommended for masking tasks

## Notes

- Temperature is configurable via `MASKING_LLM_TEMPERATURE` (default: 0)
- The default temperature is `0` for deterministic entity detection
- The `reasoning` parameter is automatically added only for DeepSeek models
- Text longer than `MASKING_LLM_MAX_LENGTH` will be automatically truncated
- Segmentation parameters (`MASKING_LLM_MAX_SEGMENT`, `MASKING_LLM_SEGMENT_OVERLAP`) have been removed

