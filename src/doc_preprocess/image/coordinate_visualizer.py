"""
坐标可视化工具
用于调试OCR识别的文本区域坐标
"""

import os
import logging
from typing import List, Dict, Any
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

logger = logging.getLogger(__name__)


class CoordinateVisualizer:
    """坐标可视化器"""

    def __init__(self):
        """初始化可视化器"""
        self.box_color = "red"
        self.box_width = 2
        self.text_color = "blue"

    def draw_ocr_boxes(self,
                      image_path: str,
                      parsed_doc,
                      output_path: str = None) -> str:
        """
        在图像上绘制OCR识别到的所有文本框

        Args:
            image_path: 原始图像路径
            parsed_doc: PaddleOCR解析结果
            output_path: 输出图像路径（可选）

        Returns:
            str: 输出图像路径
        """
        print(f"🎨 开始绘制OCR坐标框...")
        print(f"📁 输入图像: {os.path.basename(image_path)}")

        # 打开原始图像
        with Image.open(image_path) as image:
            # 转换为RGB模式
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # 创建绘图对象
            draw = ImageDraw.Draw(image)

            print(f"🖼️ 图像尺寸: {image.size[0]}×{image.size[1]}")
            print(f"📝 识别到的文本块数量: {len(parsed_doc.document_blocks)}")

            # 绘制每个文本块的边界框
            for i, block in enumerate(parsed_doc.document_blocks):
                if not block.coordinates:
                    print(f"⚠️ 块 {i+1} 没有坐标信息: {block.content[:30]}...")
                    continue

                coords = block.coordinates
                x = coords.get('x', 0)
                y = coords.get('y', 0)
                width = coords.get('width', 0)
                height = coords.get('height', 0)

                # 绘制矩形框
                self._draw_box(draw, x, y, width, height, i+1)

                # 如果有原始坐标信息，也绘制原始四边形
                if hasattr(block, 'metadata') and block.metadata and 'original_coordinates' in block.metadata:
                    original_coords = block.metadata['original_coordinates']
                    if original_coords and len(original_coords) >= 4:
                        try:
                            # 绘制原始四边形（用绿色虚线）
                            points = [(float(pt[0]), float(pt[1])) for pt in original_coords]
                            # 闭合多边形
                            points.append(points[0])
                            draw.line(points, fill = "green", width=1)
                            
                            # 在四边形的第一个点标记原始坐标
                            first_point = points[0]
                            draw.ellipse([first_point[0]-2, first_point[1]-2, 
                                        first_point[0]+2, first_point[1]+2], fill = "green")
                        except (ValueError, TypeError, IndexError):
                            pass

                # 打印坐标信息
                print(f"📦 块 {i+1}: ({x:.0f}, {y:.0f}) 尺寸 {width:.0f}×{height:.0f} - '{block.content[:20]}...'")
                
                # 打印原始坐标信息（如果有）
                if hasattr(block, 'metadata') and block.metadata and 'original_coordinates' in block.metadata:
                    original_coords = block.metadata['original_coordinates']
                    if original_coords:
                        print(f"    🔍 原始四边形: {original_coords}")

            # 确定输出路径
            if not output_path:
                base_path = Path(image_path)
                output_path = str(base_path.parent / f"{base_path.stem}_with_boxes{base_path.suffix}")

            # 保存结果
            os.makedirs(os.path.dirname(output_path), exist_ok = True)
            image.save(output_path)

            print(f"✅ 坐标可视化完成")
            print(f"📄 输出文件: {output_path}")

            return output_path

    def draw_masking_boxes(self,
                          image_path: str,
                          masking_items: List[Dict[str, Any]],
                          output_path: str = None) -> str:
        """
        在图像上绘制即将被遮挡的区域框

        Args:
            image_path: 原始图像路径
            masking_items: 遮挡项目列表
            output_path: 输出图像路径（可选）

        Returns:
            str: 输出图像路径
        """
        print(f"🎯 开始绘制遮挡区域框...")
        print(f"📁 输入图像: {os.path.basename(image_path)}")

        # 打开原始图像
        with Image.open(image_path) as image:
            # 转换为RGB模式
            if image.mode != 'RGB':
                image = image.convert('RGB')

            # 创建绘图对象
            draw = ImageDraw.Draw(image)

            print(f"🖼️ 图像尺寸: {image.size[0]}×{image.size[1]}")
            print(f"🎯 遮挡区域数量: {len(masking_items)}")

            # 绘制每个遮挡区域的边界框
            for i, item in enumerate(masking_items):
                coords = item.get('mask_coordinates', {})
                if not coords:
                    print(f"⚠️ 遮挡项 {i+1} 没有坐标信息")
                    continue

                x = coords.get('x', 0)
                y = coords.get('y', 0)
                width = coords.get('width', 0)
                height = coords.get('height', 0)

                # 使用不同颜色表示遮挡区域
                self._draw_box(draw, x, y, width, height, i+1, color = "or ange", line_width=3)

                # 打印遮挡信息
                entity_type = item.get('entity_type', 'unknown')
                original_text = item.get('original_text', '')
                print(f"🎯 遮挡 {i+1}: ({x:.0f}, {y:.0f}) 尺寸 {width:.0f}×{height:.0f} - {entity_type}: '{original_text[:20]}...'")

            # 确定输出路径
            if not output_path:
                base_path = Path(image_path)
                output_path = str(base_path.parent / f"{base_path.stem}_masking_boxes{base_path.suffix}")

            # 保存结果
            os.makedirs(os.path.dirname(output_path), exist_ok = True)
            image.save(output_path)

            print(f"✅ 遮挡区域可视化完成")
            print(f"📄 输出文件: {output_path}")

            return output_path

    def _draw_box(self, draw, x: float, y: float, width: float, height: float,
                 number: int, color: str = "red", line_width: int = 2):
        """绘制边界框"""
        # 绘制矩形框
        box = [x, y, x + width, y + height]
        draw.rectangle(box, outline = color, width = line_width)

        # 绘制编号
        try:
            # 尝试使用默认字体
            font_size = min(20, int(min(width, height) * 0.2))
            font = ImageFont.load_default()

            # 绘制编号背景
            text = str(number)
            bbox = draw.textbbox((0, 0), text, font = font)
            text_width = bbox[2] - bbox[0]
            text_height = bbox[3] - bbox[1]

            # 背景矩形
            bg_box = [x, y, x + text_width + 4, y + text_height + 4]
            draw.rectangle(bg_box, fill = color)

            # 绘制文字
            draw.text((x + 2, y + 2), text, fill = "white", font = font)

        except Exception as e:
            # 如果字体加载失败，只绘制简单的点
            draw.ellipse([x-3, y-3, x+3, y+3], fill = color)

    def create_debug_image(self,
                          image_path: str,
                          parsed_doc,
                          masking_items: List[Dict[str, Any]] = None,
                          output_dir: str = "debug_output") -> Dict[str, str]:
        """
        创建完整的调试图像集合

        Args:
            image_path: 原始图像路径
            parsed_doc: OCR解析结果
            masking_items: 遮挡项目列表（可选）
            output_dir: 输出目录

        Returns:
            Dict[str, str]: 各种调试图像的路径
        """
        print(f"🔍 创建完整调试图像集合...")

        # 确保输出目录存在
        os.makedirs(output_dir, exist_ok = True)

        base_name = Path(image_path).stem
        original_ext = Path(image_path).suffix.lower()
        if original_ext not in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp']:
            original_ext = '.png'  # 默认使用png作为fallback

        results = {}

        # 1. 绘制OCR识别框
        ocr_boxes_path = os.path.join(output_dir, f"{base_name}_ocr_boxes{original_ext}")
        results["ocr_boxes"] = self.draw_ocr_boxes(image_path, parsed_doc, ocr_boxes_path)

        # 2. 如果有遮挡项目，绘制遮挡区域框
        if masking_items:
            masking_boxes_path = os.path.join(output_dir, f"{base_name}_masking_boxes{original_ext}")
            results["masking_boxes"] = self.draw_masking_boxes(image_path, masking_items, masking_boxes_path)

            # 3. 绘制组合图像（OCR + 遮挡区域）
            combined_path = os.path.join(output_dir, f"{base_name}_combined_debug{original_ext}")
            results["combined"] = self._create_combined_debug_image(
                image_path, parsed_doc, masking_items, combined_path
            )

        print(f"🎉 调试图像集合创建完成!")
        for name, path in results.items():
            print(f"   {name}: {path}")

        return results

    def quick_debug_visualization(self, image_path: str, parsed_doc, output_dir: str = "data / debug / quick") -> str:
        """
        快速生成调试可视化图像（简化版本）

        Args:
            image_path: 原始图像路径
            parsed_doc: OCR解析结果
            output_dir: 输出目录

        Returns:
            str: 生成的调试图像路径
        """
        os.makedirs(output_dir, exist_ok = True)

        base_name = Path(image_path).stem
        original_ext = Path(image_path).suffix.lower()
        if original_ext not in ['.jpg', '.jpeg', '.png', '.bmp', '.tiff', '.webp']:
            original_ext = '.png'  # 默认使用png作为fallback

        output_path = os.path.join(output_dir, f"{base_name}_debug_boxes{original_ext}")

        return self.draw_ocr_boxes(image_path, parsed_doc, output_path)

    def create_coordinate_debug_image(self, 
                                    image_path: str, 
                                    parsed_doc, 
                                    output_path: str = None) -> str:
        """
        创建详细的坐标调试图像，同时显示矩形框和原始四边形
        
        Args:
            image_path: 原始图像路径
            parsed_doc: OCR解析结果
            output_path: 输出图像路径（可选）
            
        Returns:
            str: 输出图像路径
        """
        print(f"🔍 创建详细坐标调试图像...")
        print(f"📁 输入图像: {os.path.basename(image_path)}")
        
        # 打开原始图像
        with Image.open(image_path) as image:
            # 转换为RGB模式
            if image.mode != 'RGB':
                image = image.convert('RGB')
                
            # 创建绘图对象
            draw = ImageDraw.Draw(image)
            
            print(f"🖼️ 图像尺寸: {image.size[0]}×{image.size[1]}")
            print(f"📝 识别到的文本块数量: {len(parsed_doc.document_blocks)}")
            
            # 绘制每个文本块的坐标信息
            for i, block in enumerate(parsed_doc.document_blocks):
                if not block.coordinates:
                    print(f"⚠️ 块 {i+1} 没有坐标信息: {block.content[:30]}...")
                    continue
                    
                coords = block.coordinates
                x = coords.get('x', 0)
                y = coords.get('y', 0)
                width = coords.get('width', 0)
                height = coords.get('height', 0)
                
                # 1. 绘制转换后的矩形框（红色）
                self._draw_box(draw, x, y, width, height, i+1, color = "red", line_width=2)
                
                # 2. 绘制原始四边形（如果有，绿色）
                if hasattr(block, 'metadata') and block.metadata and 'original_coordinates' in block.metadata:
                    original_coords = block.metadata['original_coordinates']
                    if original_coords and len(original_coords) >= 4:
                        try:
                            # 绘制原始四边形
                            points = [(float(pt[0]), float(pt[1])) for pt in original_coords]
                            # 绘制四边形的四条边
                            for j in range(len(points)):
                                start_point = points[j]
                                end_point = points[(j + 1) % len(points)]
                                draw.line([start_point, end_point], fill = "green", width=2)
                            
                            # 标记四个顶点
                            for j, point in enumerate(points):
                                draw.ellipse([point[0]-3, point[1]-3, 
                                            point[0]+3, point[1]+3], fill = "green")
                                # 标记顶点序号
                                draw.text((point[0]+5, point[1]-10), f"P{j+1}", fill = "green")
                                
                        except (ValueError, TypeError, IndexError) as e:
                            print(f"⚠️ 绘制原始坐标失败: {str(e)}")
                
                # 打印详细坐标信息
                print(f"📦 块 {i+1}: '{block.content[:30]}...'")
                print(f"    📍 矩形框: x={x:.1f}, y={y:.1f}, w={width:.1f}, h={height:.1f}")
                
                if hasattr(block, 'metadata') and block.metadata and 'original_coordinates' in block.metadata:
                    original_coords = block.metadata['original_coordinates']
                    if original_coords:
                        print(f"    🔍 原始四边形: {original_coords}")
                        # 计算四边形的中心点
                        try:
                            points = [(float(pt[0]), float(pt[1])) for pt in original_coords]
                            center_x = sum(pt[0] for pt in points) / len(points)
                            center_y = sum(pt[1] for pt in points) / len(points)
                            print(f"    🎯 四边形中心: ({center_x:.1f}, {center_y:.1f})")
                        except:
                            pass
                print()
            
            # 确定输出路径
            if not output_path:
                base_path = Path(image_path)
                output_path = str(base_path.parent / f"{base_path.stem}_coordinate_debug{base_path.suffix}")
            
            # 保存结果
            os.makedirs(os.path.dirname(output_path), exist_ok = True)
            image.save(output_path)
            
            print(f"✅ 详细坐标调试图像创建完成")
            print(f"📄 输出文件: {output_path}")
            print(f"🔍 图例: 红色矩形=转换后边界框, 绿色四边形=PaddleOCR原始坐标")
            
            return output_path

    def _create_combined_debug_image(self,
                                   image_path: str,
                                   parsed_doc,
                                   masking_items: List[Dict[str, Any]],
                                   output_path: str) -> str:
        """创建组合调试图像（同时显示OCR框和遮挡框）"""
        with Image.open(image_path) as image:
            if image.mode != 'RGB':
                image = image.convert('RGB')

            draw = ImageDraw.Draw(image)

            # 绘制OCR框（蓝色）
            for i, block in enumerate(parsed_doc.document_blocks):
                if block.coordinates:
                    coords = block.coordinates
                    x, y = coords.get('x', 0), coords.get('y', 0)
                    width, height = coords.get('width', 0), coords.get('height', 0)
                    self._draw_box(draw, x, y, width, height, i+1, color = "blue", line_width=1)

            # 绘制遮挡框（红色，较粗）
            for i, item in enumerate(masking_items):
                coords = item.get('mask_coordinates', {})
                if coords:
                    x, y = coords.get('x', 0), coords.get('y', 0)
                    width, height = coords.get('width', 0), coords.get('height', 0)
                    self._draw_box(draw, x, y, width, height, f"M{i+1}", color = "red", line_width=3)

            # 保存图像
            image.save(output_path)
            return output_path