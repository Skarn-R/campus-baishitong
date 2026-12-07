# -*- coding: utf-8 -*-
"""天气工具：Open-Meteo 城市当天预报（免 API Key）。"""
from __future__ import annotations

import logging
from typing import Any

import httpx

import config
from agent.tools import ToolResult

logger = logging.getLogger("campus_guide")
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
WEATHER_CODES = {0: "晴朗", 1: "大致晴朗", 2: "局部多云", 3: "阴天", 45: "有雾", 48: "冻雾", 51: "毛毛雨", 53: "中等毛毛雨", 55: "强毛毛雨", 61: "小雨", 63: "中雨", 65: "大雨", 71: "小雪", 73: "中雪", 75: "大雪", 80: "阵雨", 81: "中等阵雨", 82: "强阵雨", 95: "雷暴", 96: "雷暴伴小冰雹", 99: "雷暴伴大冰雹"}


def _unavailable(city: str, reason: str) -> ToolResult:
    logger.warning(
        '{"event": "tool_degraded", "tool": "weather", "reason": "%s"}', reason
    )
    return {"name": "weather", "data": {"available": False, "city": city, "reason": reason}, "summary": f"暂时无法查询{city}的天气（{reason}），请稍后重试或查看官方天气服务。"}


def get_weather(city: str, timeout: float | None = None) -> ToolResult:
    """查询指定城市当天的日预报和逐小时天气，使用城市本地时区。"""
    city = city.strip()
    if not city:
        raise ValueError("city 不能为空，不能猜测查询地点")
    timeout = timeout or config.tool_timeout()
    timeout_config = httpx.Timeout(timeout, connect=min(3.0, timeout))
    try:
        with httpx.Client(timeout=timeout_config) as client:
            response = client.get(GEOCODING_URL, params={"name": city, "count": 1, "language": "zh", "format": "json"})
            response.raise_for_status()
            locations = response.json().get("results") or []
            if not locations:
                return _unavailable(city, "未找到该城市")
            location = locations[0]
            params: dict[str, Any] = {
                "latitude": location["latitude"], "longitude": location["longitude"],
                "timezone": location.get("timezone", "auto"), "forecast_days": 1,
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,sunrise,sunset",
                "hourly": "temperature_2m,precipitation_probability,weather_code",
            }
            response = client.get(FORECAST_URL, params=params)
            response.raise_for_status()
            forecast = response.json()
    except httpx.TimeoutException:
        return _unavailable(city, "查询超时")
    except httpx.HTTPError:
        return _unavailable(city, "天气服务连接失败")
    except (KeyError, ValueError, TypeError):
        return _unavailable(city, "天气服务返回数据异常")

    daily = forecast.get("daily", {})
    if not daily.get("time"):
        return _unavailable(city, "没有当天预报数据")
    date_value = daily["time"][0]
    hourly = forecast.get("hourly", {})
    times, temps = hourly.get("time", []), hourly.get("temperature_2m", [])
    rain, codes = hourly.get("precipitation_probability", []), hourly.get("weather_code", [])
    hours = []
    for i, timestamp in enumerate(times):
        if i >= len(temps):
            break
        hours.append({
            "time": timestamp.split("T")[-1], "temperature_c": temps[i],
            "precipitation_probability_pct": rain[i] if i < len(rain) else None,
            "condition": WEATHER_CODES.get(codes[i], "天气情况未知") if i < len(codes) else "天气情况未知",
        })
    code = daily.get("weather_code", [None])[0]
    place = location.get("name", city)
    country = location.get("country", "")
    display_city = f"{place}（{country}）" if country else place
    data = {
        "available": True, "city": display_city, "date": date_value,
        "timezone": forecast.get("timezone", location.get("timezone")),
        "condition": WEATHER_CODES.get(code, "天气情况未知"),
        "temperature_max_c": daily.get("temperature_2m_max", [None])[0],
        "temperature_min_c": daily.get("temperature_2m_min", [None])[0],
        "precipitation_probability_max_pct": daily.get("precipitation_probability_max", [None])[0],
        "sunrise": daily.get("sunrise", [None])[0], "sunset": daily.get("sunset", [None])[0],
        "hourly": hours, "source": "Open-Meteo",
    }
    summary = f"{display_city}{date_value}预报：{data['condition']}，最高 {data['temperature_max_c']}°C，最低 {data['temperature_min_c']}°C，最高降水概率 {data['precipitation_probability_max_pct']}%。"
    return {"name": "weather", "data": data, "summary": summary}
