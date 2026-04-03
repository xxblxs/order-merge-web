"""图片拼接服务

将列表页与匹配的详情页纵向拼接成长截图。
支持任意订单号格式（丰田 S+数字、保时捷 SRV_xxx 等）。
"""

import io
from typing import Dict, List, Tuple

from PIL import Image


def load_image_from_bytes(data: bytes) -> Image.Image:
    """从字节数据加载图片。"""
    return Image.open(io.BytesIO(data)).convert("RGB")


def resize_to_width(img: Image.Image, target_width: int) -> Image.Image:
    """按比例缩放到指定宽度。"""
    if img.width == target_width:
        return img
    ratio = target_width / img.width
    new_height = int(img.height * ratio)
    return img.resize((target_width, new_height), Image.LANCZOS)


def concat_vertical(images: List[Image.Image]) -> Image.Image:
    """将多张图片纵向拼接，统一宽度为第一张的宽度。"""
    if not images:
        raise ValueError("No images to concatenate")
    target_width = images[0].width
    resized = [resize_to_width(img, target_width) for img in images]
    total_height = sum(img.height for img in resized)
    canvas = Image.new("RGB", (target_width, total_height), "white")
    y = 0
    for img in resized:
        canvas.paste(img, (0, y))
        y += img.height
    return canvas


def image_to_bytes(img: Image.Image) -> bytes:
    """将图片转为 PNG 字节数据。"""
    buf = io.BytesIO()
    img.save(buf, "PNG")
    buf.seek(0)
    return buf.read()


def merge(
    files: Dict[str, bytes],
    mapping: dict,
) -> List[Tuple[str, bytes]]:
    """
    根据映射关系拼接图片。

    Args:
        files: {filename: image_bytes}
        mapping: {
            "list_pages": [{"file": "xxx.png", "order_ids": [...]}],
            "detail_pages": [{"file": "yyy.png", "order_id": "..."}]
        }

    Returns:
        [(output_filename, png_bytes), ...]
    """
    # 建立 order_id → detail 文件名 的映射
    detail_map = {}
    for d in mapping.get("detail_pages", []):
        detail_map[d["order_id"]] = d["file"]

    results = []
    for i, lp in enumerate(mapping["list_pages"], 1):
        list_img = load_image_from_bytes(files[lp["file"]])

        # 按订单号顺序查找对应的详情页
        detail_imgs = []
        for oid in lp["order_ids"]:
            if oid in detail_map:
                detail_imgs.append(
                    load_image_from_bytes(files[detail_map[oid]])
                )

        # 拼接：列表页 + 所有匹配的详情页
        if detail_imgs:
            merged = concat_vertical([list_img] + detail_imgs)
        else:
            merged = list_img

        out_name = f"输出_列表页{i}_含详情.png"
        results.append((out_name, image_to_bytes(merged)))

    return results
