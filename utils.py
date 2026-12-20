#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""通用工具：把 Decimal / datetime 等转成可 JSON 序列化的格式（对应项目文档 utils.py）"""
import json
from datetime import date, datetime
from decimal import Decimal


class DecimalEncoder(json.JSONEncoder):
    """自定义JSON编码器，处理Decimal类型"""

    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        if isinstance(obj, (datetime, date)):
            return obj.isoformat()
        if hasattr(obj, "__dict__"):
            return obj.__dict__
        return super().default(obj)


def serialize_for_json(data):
    """将数据序列化为JSON可序列化的格式"""
    if isinstance(data, (list, tuple)):
        return [serialize_for_json(item) for item in data]
    if isinstance(data, dict):
        return {key: serialize_for_json(value) for key, value in data.items()}
    if isinstance(data, Decimal):
        return float(data)
    if isinstance(data, (datetime, date)):
        return data.isoformat()
    return data


def safe_json_dumps(data, **kwargs):
    """安全的JSON序列化函数，自动处理Decimal等不可序列化类型"""
    return json.dumps(data, cls=DecimalEncoder, **kwargs)
