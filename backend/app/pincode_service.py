from typing import Any
from app.guardrails import validate_pincode_format

# Local Indian pincode prefix serviceability fallback when TMS is offline/unconfigured
SERVICEABLE_PREFIXES = {
    "11": ("Delhi", True),
    "12": ("Gurugram / Haryana", True),
    "20": ("Noida / UP", True),
    "22": ("Lucknow", True),
    "30": ("Jaipur", True),
    "38": ("Ahmedabad", True),
    "40": ("Mumbai", True),
    "41": ("Pune", True),
    "50": ("Hyderabad", True),
    "56": ("Bengaluru", True),
    "60": ("Chennai", True),
    "64": ("Coimbatore", True),
    "70": ("Kolkata", True),
    "80": ("Patna", True),
}


async def check_pincode_serviceability(
    pincode: str, tms_client: Any = None, tms_api_key: str = ""
) -> dict[str, Any]:
    clean = (pincode or "").strip()
    if not validate_pincode_format(clean):
        return {
            "pincode": clean,
            "valid_format": False,
            "serviceable": False,
            "cod_eligible": False,
            "city": None,
            "source": "local_format_check",
            "reason": "Pincode must be a valid 6-digit Indian postal code.",
        }

    # Try live TMS /v1/pincodes/{pincode} when a key & client are present
    if tms_client is not None and tms_api_key:
        try:
            res = await tms_client.check_pincode(clean, tms_api_key=tms_api_key)
            if isinstance(res, dict) and "serviceable" in res:
                return {
                    "pincode": clean,
                    "valid_format": True,
                    "serviceable": bool(res.get("serviceable", False)),
                    "cod_eligible": bool(res.get("cod_eligible", res.get("cod", True))),
                    "city": res.get("city"),
                    "source": "tms_live",
                    "reason": res.get("reason") or ("Serviceable" if res.get("serviceable") else "Not serviceable by courier"),
                }
        except Exception:
            pass

    # Local fallback dataset
    prefix2 = clean[:2]
    if clean.endswith("999") or prefix2 in ("99", "00"):
        return {
            "pincode": clean,
            "valid_format": True,
            "serviceable": False,
            "cod_eligible": False,
            "city": None,
            "source": "local_dataset",
            "reason": "Pincode is currently non-serviceable.",
        }

    city_info = SERVICEABLE_PREFIXES.get(prefix2)
    return {
        "pincode": clean,
        "valid_format": True,
        "serviceable": True,
        "cod_eligible": city_info[1] if city_info else True,
        "city": city_info[0] if city_info else "India",
        "source": "local_dataset",
        "reason": "Serviceable",
    }
