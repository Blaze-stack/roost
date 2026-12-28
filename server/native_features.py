"""Native VicoHome feature catalog and local settings model.

The catalog is taken from selectsingledevice.json for CG625-BD2-W5K1 and from
strings in stock 1.19.900 dev_app / recovery_app / dev_mcu_daemon.
Settings stored here are the local desired state. camera.py passes on the ones the
camera's own connection can set (camera.SETTINGS).
"""
from __future__ import annotations

import copy

FEATURE_CATALOG = {
    "model": "CG625-BD2-W5K1",
    "display_model": "BF01",
    "firmware": "1.19.900",
    "preservation": {
        "policy": "overlay-only",
        "unchanged": [
            "boot.bin",
            "uImage.lzo",
            "rootfs_camera.cpio.lzo",
            "recovery.bin",
            "batcam_mcu.bin",
            "sub_mcu_hc32l110c6ua",
            "ble images",
            "sensor tags",
            "all stock files inside system.bin",
        ],
        "added": [
            "system/local/dropbear",
            "system/local/local_agent.sh",
            "system/local/local.conf",
        ],
        "note": "Stock dev_app, MCU daemon, sleep-plan dual config, and battery/solar MCU APIs are not modified or removed.",
    },
    "features": [
        {
            "id": "sleep_dormancy",
            "name": "Night sleep / dormancy plan",
            "native": True,
            "firmware": [
                "deviceDormancySupport=1",
                "dormancyPlanSwitch",
                "module/dormancy/src/dormancyManager.c",
                "SleepPlan_ManualSleep / SleepPlan_ManualWakeup",
                "sleepPlan.cfg saved in dual config",
                "hour plan fields nBeginHour/nBeginMinute/nEndHour/nEndMinute/nEnable",
                "mqtt deviceDormancy",
            ],
            "local_server": "settings.sleep and telemetry dormancy",
            "applied_to_camera": False,
        },
        {
            "id": "charge_auto_power_on",
            "name": "Auto turn on at full charge or battery threshold",
            "native": True,
            "firmware": [
                "supportChargeAutoPowerOn=1",
                "chargeAutoPowerOnSwitch",
                "chargeAutoPowerOnCapacity",
                "ADDX_MCU_SetChargeAutoPowerOn",
                "mcu_set_charge_auto_poweron",
                "isLowBatShutdown / isAutoPowerOnEnable / autoPowerOnCapacity",
            ],
            "local_server": "settings.power.chargeAutoPowerOnSwitch and chargeAutoPowerOnCapacity",
            "applied_to_camera": False,
        },
        {
            "id": "solar_battery",
            "name": "Solar charging and battery",
            "native": True,
            "firmware": [
                "chargingMode",
                "isCharging",
                "batteryLevel",
                "isSolar",
                "solarModelNo / solarSn / solarDetectType / solarInside",
                "sp1_solar_state / sp1_solar_vol / sp1_solar_adc",
                "chargeFull / chargeEn / resumeChargeCapacity / fullChargeMaxDuration",
                "quantityCharge",
                "SOLAR_LOWBAT",
            ],
            "local_server": "telemetry battery, charging, chargingMode, solar status plus settings.power",
            "applied_to_camera": False,
        },
        {
            "id": "pir_motion",
            "name": "PIR / motion sensitivity and recording",
            "native": True,
            "firmware": [
                "pirSensitivityOptions high/mid/low",
                "pirRecordTimeOptions 10s-180s",
                "pirCooldownTimeOptions",
                "pirRecordingImageQuality",
                "P824M",
            ],
            "local_server": "settings.pir and motion events",
            "applied_to_camera": False,
        },
        {
            "id": "sd_storage",
            "name": "SD card storage, status, and clip playback",
            "native": True,
            "firmware": [
                "supportSDCardslot=1",
                "/tmp/sdcard/DCIM/record.data",
                "module/playback/src/ipc_playback.c",
                "PlayBack_GetRecordFileList",
                "sdCardPirRecordTime",
                "sdCardCooldownSeconds",
                "supportSdCardVideoModes=eventual",
            ],
            "local_server": "telemetry sd card and uploaded clip list/playback",
            "applied_to_camera": False,
        },
        {
            "id": "audio",
            "name": "Two-way audio and speaker volume",
            "native": True,
            "firmware": [
                "liveAudioToggleOn",
                "recordingAudioToggleOn",
                "liveSpeakerVolume",
                "voiceVolume / voiceVolumeSwitch",
                "alarmVolume",
                "play talk / CODEC_AudioPlayTalkSetVol",
                "supportLiveAudioToggle=1",
                "supportVoiceVolume=1",
                "supportAlarmVolume=1",
            ],
            "local_server": "settings.audio. Local two-way talk is not bridged yet.",
            "applied_to_camera": False,
        },
        {
            "id": "image",
            "name": "White light, night vision, mirror/flip, resolution",
            "native": True,
            "firmware": [
                "supportWhiteLight=true",
                "supportNightVisionSwitch=true",
                "nightVisionModeOptions 0/1",
                "nightVisionSensitivityOptions 50/20/8",
                "deviceSupportMirrorFlip=true",
                "deviceSupportResolution 2304x1296 / 640x360 / auto",
                "videoResolutionOptions 2k/mid",
                "supportImageQuality auto/low/medium/high",
            ],
            "local_server": "settings.image",
            "applied_to_camera": False,
        },
        {
            "id": "sharing",
            "name": "Camera sharing / multi-user access",
            "native": True,
            "firmware": [
                "Cloud account sharing. Device reports role/roleName and viewerType on live sessions.",
                "Observed account roleName=user, adminName present.",
            ],
            "local_server": "role-based share tokens and /share/<token> viewer page",
            "applied_to_camera": False,
        },
        {
            "id": "rtsp",
            "name": "Built-in RTSP",
            "native": True,
            "firmware": ["module/rtspserver", "MainStream", "SubStream", "hardware_test rtsp=1"],
            "local_server": "optional HLS pull and RTSP path advertisement",
            "applied_to_camera": False,
        },
    ],
}

DEFAULT_SETTINGS = {
    "sleep": {
        "dormancyPlanSwitch": True,
        "deviceDormancyWakeTime": None,
        "plans": [],
        "utcOffset": None,  # minutes, from the browser that saved the plan
    },
    "power": {
        "batterySaver": "always",  # sleep when nobody is watching: always, in the hours above, or never
        "chargeAutoPowerOnSwitch": False,
        "chargeAutoPowerOnCapacity": 100,
        "chargingMode": 2,
        "resumeChargeCapacity": None,
        "fullChargeMaxDuration": None,
        "quantityCharge": False,
        "planOn": True,  # record less often while the battery is low: see power.py
        "planBelow": 15,
        "planCooldown": "300s",
    },
    "pir": {
        "pirSensor": True,
        "pirSensitivity": "mid",
        "pirRecordTime": "15s",
        "sdCardPirRecordTime": "15s",
        "pirCooldown": "60s",
        "pirRecordingImageQuality": "auto",
        "sdCardCooldownSwitch": False,
        "sdCardCooldownSeconds": "60s",
    },
    "sd": {
        "sdCardVideoMode": "eventual",
    },
    "audio": {
        "liveAudioToggleOn": True,
        "recordingAudioToggleOn": True,
        "liveSpeakerVolume": 100,
        "voiceVolumeSwitch": True,
        "voiceVolume": 100,
        "alarmVolume": 50,
    },
    "notifications": {
        "motion": True,
        "birds": True,
        "battery": True,
        "updatedAt": None,
    },
    "image": {
        "whiteLight": 0,
        "nightVisionMode": 0,
        "nightVisionSensitivity": "20",
        "mirrorFlip": 0,
        "videoResolution": "2k",
        "recResolution": "2304x1296",
        "imageQuality": "auto",
    },
}

ENUMS = {
    ("power", "planCooldown"): ["180s", "300s", "600s", "1200s", "1800s"],
    ("power", "batterySaver"): ["always", "schedule", "never"],
    ("pir", "pirSensitivity"): ["high", "mid", "low"],
    ("pir", "pirRecordTime"): ["10s", "15s", "20s", "60s", "120s", "180s"],
    ("pir", "sdCardPirRecordTime"): ["10s", "15s", "20s", "60s", "120s", "180s"],
    ("pir", "pirCooldown"): ["10s", "30s", "60s", "180s", "300s", "600s", "1200s", "1800s"],
    ("pir", "sdCardCooldownSeconds"): ["10s", "30s", "60s", "180s", "300s", "600s", "1200s", "1800s"],  # no longer used: pirCooldown counts for both
    ("pir", "pirRecordingImageQuality"): ["auto", "low", "medium", "high"],
    ("sd", "sdCardVideoMode"): ["eventual"],
    ("image", "nightVisionMode"): [0, 1, "0", "1"],
    ("image", "nightVisionSensitivity"): ["50", "20", "8", 50, 20, 8],
    ("image", "videoResolution"): ["2k", "mid"],
    ("image", "recResolution"): ["2304x1296", "640x360", "auto"],
    ("image", "imageQuality"): ["auto", "low", "medium", "high"],
}

BOOL_KEYS = {
    ("sleep", "dormancyPlanSwitch"),
    ("power", "chargeAutoPowerOnSwitch"),
    ("power", "quantityCharge"),
    ("power", "planOn"),
    ("pir", "pirSensor"),
    ("pir", "sdCardCooldownSwitch"),
    ("audio", "liveAudioToggleOn"),
    ("audio", "recordingAudioToggleOn"),
    ("audio", "voiceVolumeSwitch"),
    ("notifications", "motion"),
    ("notifications", "birds"),
    ("notifications", "battery"),
}

INT_RANGES = {
    ("power", "chargeAutoPowerOnCapacity"): (1, 100),
    ("power", "chargingMode"): (0, 10),
    ("power", "planBelow"): (5, 60),
    ("audio", "liveSpeakerVolume"): (0, 100),
    ("audio", "voiceVolume"): (0, 100),
    ("audio", "alarmVolume"): (10, 100),
    ("image", "whiteLight"): (0, 1),
    ("image", "mirrorFlip"): (0, 1),
}


def default_settings() -> dict:
    return copy.deepcopy(DEFAULT_SETTINGS)


def _as_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)) and value in (0, 1):
        return bool(value)
    if isinstance(value, str) and value.lower() in ("true", "1", "yes", "on"):
        return True
    if isinstance(value, str) and value.lower() in ("false", "0", "no", "off"):
        return False
    raise ValueError("expected boolean")


def _validate_plan(plan) -> dict:
    if not isinstance(plan, dict):
        raise ValueError("sleep plan must be an object")
    weekday = plan.get("weekday", plan.get("planDay"))
    if weekday is None:
        raise ValueError("sleep plan needs weekday 0-6")
    weekday = int(weekday)
    if weekday < 0 or weekday > 6:
        raise ValueError("weekday must be 0-6")
    periods = plan.get("periods", plan.get("stPlans", []))
    if not isinstance(periods, list):
        raise ValueError("periods must be a list")
    clean_periods = []
    for period in periods:
        if not isinstance(period, dict):
            raise ValueError("period must be an object")
        start_h = int(period.get("startHour", period.get("nBeginHour", 0)))
        start_m = int(period.get("startMinute", period.get("nBeginMinute", 0)))
        end_h = int(period.get("endHour", period.get("nEndHour", 0)))
        end_m = int(period.get("endMinute", period.get("nEndMinute", 0)))
        enabled = period.get("enabled", period.get("nEnable", True))
        for hour in (start_h, end_h):
            if hour < 0 or hour > 23:
                raise ValueError("hour must be 0-23")
        for minute in (start_m, end_m):
            if minute < 0 or minute > 59:
                raise ValueError("minute must be 0-59")
        clean_periods.append({
            "startHour": start_h,
            "startMinute": start_m,
            "endHour": end_h,
            "endMinute": end_m,
            "enabled": _as_bool(enabled),
        })
    return {"weekday": weekday, "periods": clean_periods}


def merge_settings(current: dict, update: dict) -> dict:
    if not isinstance(update, dict):
        raise ValueError("settings must be an object")
    merged = copy.deepcopy(current)
    for group, values in update.items():
        if group not in DEFAULT_SETTINGS:
            raise ValueError(f"unknown settings group: {group}")
        if not isinstance(values, dict):
            raise ValueError(f"{group} must be an object")
        for key, value in values.items():
            if key not in DEFAULT_SETTINGS[group]:
                raise ValueError(f"unknown setting: {group}.{key}")
            if group == "sleep" and key == "plans":
                if not isinstance(value, list):
                    raise ValueError("plans must be a list")
                merged[group][key] = [_validate_plan(p) for p in value]
                continue
            if group == "notifications" and key == "updatedAt":
                # Server-managed timestamp; only meaningful when loading settings.json.
                merged[group][key] = None if value in (None, "") else int(value)
                continue
            if group == "sleep" and key == "utcOffset":
                merged[group][key] = None if value is None else max(-840, min(840, int(value)))
                continue
            if group == "sleep" and key == "deviceDormancyWakeTime":
                merged[group][key] = None if value in (None, "") else int(value)
                continue
            if (group, key) in BOOL_KEYS:
                merged[group][key] = _as_bool(value)
                continue
            if (group, key) in INT_RANGES:
                number = int(value)
                lo, hi = INT_RANGES[(group, key)]
                if number < lo or number > hi:
                    raise ValueError(f"{group}.{key} must be {lo}-{hi}")
                merged[group][key] = number
                continue
            if (group, key) in ENUMS:
                allowed = ENUMS[(group, key)]
                if value not in allowed:
                    raise ValueError(f"{group}.{key} must be one of {sorted(set(map(str, allowed)))}")
                if key in ("nightVisionMode", "nightVisionSensitivity"):
                    merged[group][key] = int(value) if key == "nightVisionMode" else str(value)
                else:
                    merged[group][key] = value
                continue
            if key in ("resumeChargeCapacity", "fullChargeMaxDuration"):
                merged[group][key] = None if value in (None, "") else int(value)
                continue
            merged[group][key] = value
    return merged


def may_sleep(settings: dict, now: float, zone: str = "") -> bool:
    """Whether the battery saver is on at this moment."""
    from datetime import datetime, timedelta, timezone
    from zoneinfo import ZoneInfo

    mode = settings["power"].get("batterySaver", "always")
    if mode != "schedule":
        return mode == "always"
    offset = settings["sleep"].get("utcOffset")
    try:
        tz = ZoneInfo(zone) if zone and zone.upper() != "UTC" else timezone(timedelta(minutes=offset or 0))
    except (OSError, ValueError, KeyError):
        tz = timezone(timedelta(minutes=offset or 0))
    here = datetime.fromtimestamp(now, tz)
    today, minute = (here.weekday() + 1) % 7, here.hour * 60 + here.minute  # 0 is Sunday
    for plan in settings["sleep"].get("plans") or []:
        for period in plan["periods"]:
            start = period["startHour"] * 60 + period["startMinute"]
            end = period["endHour"] * 60 + period["endMinute"]
            if not period["enabled"]:
                continue
            if start < end:
                inside = plan["weekday"] == today and start <= minute < end
            else:  # past midnight
                inside = (plan["weekday"] == today and minute >= start) or ((plan["weekday"] + 1) % 7 == today and minute < end)
            if inside:
                return True
    return False
