"""Pinned TEK v1 and the stock-only extension for formal oil price profiles."""

import base64
import hashlib
import json
import zlib

from . import __version__

PROFILE = "xborder.profile/1"
V2 = "xborder.export/2"
FIELD = "realized_oil_price_usd_bbl"
UNIT = "USD/bbl"
SCENARIOS = ["low", "base", "high"]
PERIOD = "explicit_forecast"
TAIL = "model_default"
CONVERSION = "requested_value / latest realized_oil_price_usd_bbl"

_SCHEMA_SHA256 = "e16a0cfc6a4dcb18cbab14880ab515281609d20d3a887be3e5c711316810faae"
# docs/xborder_export_v1.schema.json, zlib level 9 then base64, split at 76 bytes.
_SCHEMA = (
    b"eNrtXFuP2zYWfp9fQXjz0LTy3HpB25cgDZJtFmkSJNnFNhOvQEu0zUa3kNRcMpnfte/7y/aQ1IWk"
    b"KFmy3aCLLRBkbIk8JA8Pv3Olb48Qmt3j0YakePYjmm2EKPiPJye/8Tyb68fHOVufxAyvxMn56fnp"
    b"/Oz8pGofyM6CioTIrv/8KWcxYYhcFzkT6PIM/eff6Oz4m+NTVLB8RaGV6hATHjFaCJpnstsrguN5"
    b"niU3iBFOMIs2iGe44JtcHKOXjEYEUY5ohj6UuSAoKhkjWXSDChiKbzAjaJXDJ5FH7wP1sMyoUM8e"
    b"v3ly8urx0zfH6HmZJCglOOPwFl9imuBlQuB5jopymdAIy9kg6LOCSWwywjmKEkzT42qNN4VaYr78"
    b"jURCP4M1wWiCEg5vbuEJPGv4eDuL8owL2ed6qdhyrNlycja7C3RjIBCXkVCtSVam8OFiptYxC9CM"
    b"iJX8wwgVs4XdhbDwkjCu+XfbTI4LRrO17JTS7BnJ1mIDj8/qvvwmXebJlB4ZTsmU9vXW9PQpsBCE"
    b"qT3/18XD+dvF7dd39wxuwE6bPS9mwJMlYbJrBvs3W0iuXEdJyekl+YVmNFU8O60pKPkIMQ/zlaKT"
    b"Z+SF/HRxO7vHiPw0+8vJvZis+EmMBYGRUfeNoCnhAqeFfl2vQk3grtmHTcniRG98h0L9ruF7XrKo"
    b"aluTw4zhG7kwKkjqJ6O7ze4a5uJLgsVkMrpbSwaDxK5wJPyt27fN7JU8eieo3tTtpLj6WsnndRsl"
    b"y75G6sUdNFItod2HkjISy72zzpVzcPoOhS3wpjC7gmrJnkeMnO12dtTZmQ6H4ftCLQjHMZUAg5OX"
    b"JmiscMKJatCIqiKhwcQPMR3kaHDG2g9jT5pRqqfVLriP3dODs5vtp8c9HhW5ZhLWVlYzXBwZTXZb"
    b"qiFUlpB+zqUa9Czcayb56Pmvsy0Mkes4ADv08RnBD79ATGDHKHTcxhNzoq1OMrXDF9+efv/p7PvT"
    b"+xen8x8qNTHMSa0mm3dUr8TmoqFi6gnJid/dtTTFhmQdhvs2wkAz49lQ+2pjsCi5rfENg0RrSeiN"
    b"kzAvRVG2qt8gQrMo14rZebNteI1lFKQDGAFDFJjGPj4xKfQDbLLo4SwrgVa7hn0JguV2hVkcnp2n"
    b"U2h1SLlP7O/mt/ZzI2VH9f8awJX0t2aeNkxeMGlWDpssteqL61l3zSJYb4rV6VCNHEPp3bv49pu7"
    b"ufxzXv9pjab2PLa73RniqGWsMdBc9m1fbhvzzRcPfrw4PVvAt0/ncCy/XtyH7/Nv5YPmA7R59+4Y"
    b"Pnx1/wF8fvvp4qv5YqDj/XszE/1Ms8pdjGF5DwLksrTNz3ZDfKaj9RhfV4/PLIgi9h4fgmLGwRy4"
    b"pOLAU10zfZ5NlHJMRfNVazSOmsH8zDqvgFv0Q0meVkQEK4n1GjyE+t1Z93z5UVxuXlCxPLAZFVTL"
    b"azF+m1Glz53taz5UYIViEtEU/kos4cfoVQ5Ch9KSC5RHoLiksykHO0aPrwXDKKY8ystM6PYoIyRG"
    b"WS7QkiAGXSsytihX5vseklyyKc5axUxoQy5JHGJxOFUOTvb5t9+59Lb4d6C48Xy1uP3uGwVXW0YQ"
    b"uFIcngGWOfAYZ1uJwPqk7x6uQBGReCdqw9IpNyRwmBw07AnqZewnoS8ygiIM7k6Y4oyuiJRJKZBg"
    b"C4SV34FIJtjNMXq4hAMSEZSvEEbV6hFhTEYxEryWURMppSBf0AL+NaENR1QrF3EPUY3ymEyVVQ4s"
    b"ZC4EjuhXcvD0BLkWozoO76iad2DMJTDpj9tIi5WWd70rN1PM3sf5VdYH5Q6dbXafPJebESEZqacf"
    b"zt/i+Uc4u+F88dXJ/S/tB6Db0/jezDHbTHyYBgoOGVgU8NhrNw8s3Vz+zXNw8vlEiRre45YSzQRZ"
    b"a+2YNkrxbMCqDGxvwZA7tSM2dNSLX1i9xiCID0Ve//xwDpTlqf/7myfz79GzJ+iXSqykVgMRRT+f"
    b"IxW6RSJHeUbmS8xBryU0IxU+OIsAy/vq0CLZt8+O6Wr2myavMoytrdL1x/sP7s3s3TqQIO+06Qff"
    b"aHDq1hQIoEfPnqK/vX7xHC1vpLmCVzBvlBeaPFp/pIU0gPK0AH0g42Xmdg/jZYNMgZaGHRCSRyTD"
    b"jOb7ACT4mWSybaR9i1DFAHioYh47SLOBMKZAzKW7c/rp4mz+w0LFLL68r6VOfdHe0AV5vJD+0IP6"
    b"mQOB/Qjkmm6W+3nnWt1W5zPvSQY7WzOi5cPoQZR1vk/vxqbfnYgOLomQMjatI02LhILlVlv0YRNN"
    b"GE3iI2ClHcCpvJZNnsSm91Jm7zN5ViwjFQYWOBuR6Eg7+Q2rf/ieZrE9jRj2XZ0AzAAH5KccrJoE"
    b"F72TibA0l5P8KgTsp05YahWtlG0Ef1UiKi643RuEP5V4E6aV9WfKYU3GgX3CCiLAA3OQfSZBBgSC"
    b"EZpdgsmbwua6TVbAEEFCcg07GFERfiQs75C53mDw4ugyIe6rKIeZahruq6yMwCVgYQLmdnQTdfsK"
    b"Em1C/cZ4sfAerWaJ4ZrlV5XhNVq4rjDLAMi2Znm24d4wjrtIugUlB4BjCBZGHPqeI731wLrH0XfA"
    b"eg/NwAHole6hDfZtX/VoP1fwHzgpSZP51hlqT/ZbJ7pV1vsYPX31KmjiFQHSU0Q4i1HNBCT71AGQ"
    b"FcPa7jxutS5OEiMXZWYlBkLrPihpov4KQpxwbxNq71BysL0vzGtQGzG/AdysodEAzMXYyVpwbs00"
    b"MDRFw4h6qEOuoyFe4f5OU3cCgP7ZSz33u8xcaa6Dz7vZYEsxL6wVHJlQXpuoqzKLX3vMVM/B6CbF"
    b"6359zBnyigYPkdS/dx3F5Kjgtnmrat1OgwfMadtvL1m9BnMpNnObeoJdjf81yYicRRPj7EnZtj0u"
    b"AUcVevrMHCf7JhmprDcYPlQJk7AyD3QEWsJpWGaqmYwyWhYRtCewhyK8gfajggemjqwkhx/KxwY5"
    b"8tdteERUK3fMybQeG7rebOnR6xtv9Rg74QfK3+9vGBkE1SaqcHHJyCEJg5kJCCWTuPtURGlS1xUN"
    b"sU9pVC0rqgZvaxzfcaGHo+6aidPL0ZqT6VPJ2h1QXgcYjTHJ4rC41JSuSaz9mfbY2l4Jn+gSanuU"
    b"AVaybFrPZm6AhbDWZSlqFgyTGGmbW0A3AGf9AORFl86J6j0RwxLtF1KPvPn3ezcLeSfbdAr++xB+"
    b"pGFiAThYY9fWOk5dMiThZDsZOz0qAXqEAQP8Jdf76FhFINwlq6N7NoWjh8OZtjxpq77vat8BPO9T"
    b"zL78tu3nT4SZ5bT2LCc7otENJUk8cXL4Ji/FtD4CXNKkws0wwuuJsNvmx/fL4XmF1i+QHWnqyIy9"
    b"v/buOXvTz/kuX7vLPkh84A047+9JjNQSj9HLx8rPf/mT8vDTMhG0SGR5wxu5U0jvFHr08K+vZGZY"
    b"1scDkiEc/1ZyUDIyhhCofLF8Wuiye0XYThZXdb5/TOsdJhdq8Pvj2+Wd/GNHtfV7mZaH6qmi8xb+"
    b"bS0NRIMhi8DfYyACMtzBEwdoxvL03F7ftxjM7fU6N0O8bBycPzfr992s/0cvsbHSOhKj3/zP+Al/"
    b"mvIHMeWDfRlhXo+o1GDvgq3J1Cpzq1sh685fWeprsgEAD0OZqphoDU9O08I4NI9DgC8mDnLJoyJI"
    b"svgg5NqbANvTppZgu4U0NA6FSN3n+ZITJmsUpYHDQFpCMO18DRmRtxKJl4gu7acf4S3hgqa4mzs1"
    b"mgAXiAwNeFKvWY0H4CgkwEHMWoJbM6p1y9hC2LaO88jU8ZRPr5nFfGTkarg4ppHsoJLXwJHCwBKi"
    b"oJGBwFzjfi7Bo+e/NldggybLp/ySxuKXo4K9fwWnPr9SLoPimzb+MxIRzgG0khvU7u2+2UHr0A/c"
    b"AekF5K2XPqahp3ENx7Bn2kM2dlpD69oCpjrRrlK80+HUuMm0BRDl6QM9T64jQmIeXtbjdc9Rn1Tr"
    b"q5FeOhNltSdz7J9fzU0Vd/Hc0Jp+t6vnqMgL4vrKuC6UU8XVSM4KXOfnsjAYlVzdMQeXGuvyBYR5"
    b"6yY7DrJT2jhZQfquiC2TXHr6KtwPMI4LWQNT2zkGvM4WOyKbWQGSM/qxJ47dcc55ngCDQv+1Nhk+"
    b"07F6RhLaZNiqwETI8lzwsMg5p50o/uTCLqtuxdWqja4+GvK7digyPnQJ4LQyQBNCumT6KwE97rFr"
    b"qviV8rbbvbU2UzU87p58DvfAh+vm8ejDddckMlZVH4fAFfZFMHTxsyuQrnjd9Tu9ff6EP2PvEf4D"
    b"qcl6PLfKYpRT4XKrw6Eudhi6WGGHV4v24fkTVduHYmXcyEoKJCspuCqJkgFPbF39ClRwswBDDPAe"
    b"bJ18pQBdcxIpNeRek3Hu+04G9gkZjOnXhIf0ACjXDc7WTlXM69ePZa/Xb+GvXRUqs5k4Am+BsPTA"
    b"WRxVscb7iPbmYkbQPOB1/r1S2t7L2TvHij2XtV2c7waPai+9T4F50LJfymr3csilXDi3r++8TqJ9"
    b"Rfxgy+jegfe61sMu9ghXe4zHPMFzHvagPU0XUy+4u/XT9rX6zypGwxGAjvgcLhrclnT7cFeZ6nbh"
    b"ziVRMdFxzTHnZVr4Lq3tfOB3KBp3M7gjbxWomwK+a+SVzqBij1sS9ZxkIX8of7wnLhNH/+hjFCZY"
    b"4emHEvQZWAMyMrIYeaGqrr9u86zeeQeemSz2TDLUBzXcLZypr2o5R0beO5UFyIzqS6n5akVVyY0G"
    b"XhXt1aoHPCbQQnZ5RFEwTLnUEzvNaI2Lg2ZNYNwSZnPI/H4nZ187HB5Lp9ec6doifZZEV6d7ccWL"
    b"Hj0YMSxBXflw9+czJlp29aRcOjYATx+kJ9My5Td3Jk+hjrZ4fqDG0RDTiI35/ZnPE8Z0fjpJH1WP"
    b"i9Yas+OTYINesUHQ9rIdOzfwGI2BbcPYVsOuLDSQuL1IUQHs6OC0XxuMjAfLX707ujv6L3ilWwI="
)


def schema_bytes() -> bytes:
    """Load the exact original bytes without filesystem or network access."""
    try:
        data = zlib.decompress(base64.b64decode(_SCHEMA, validate=True))
    except (ValueError, zlib.error) as exc:
        raise RuntimeError("XBorder export schema resource is corrupt") from exc
    if hashlib.sha256(data).hexdigest() != _SCHEMA_SHA256:
        raise RuntimeError("XBorder export schema SHA-256 mismatch")
    return data


def _closed(**properties):
    return dict(type="object", properties=properties, required=list(properties), additionalProperties=False)


def profile_schema():
    item = _closed(
        field={"const": FIELD}, mode={"const": "absolute"}, value={"type": "number", "minimum": 0},
        unit={"const": UNIT}, period={"const": PERIOD}, source={"const": "user_explicit"},
        scenarios=dict(type="array", minItems=3, maxItems=3, uniqueItems=True, items={"enum": SCENARIOS}),
    )
    return {"$schema": "https://json-schema.org/draft/2020-12/schema", **_closed(
        schema={"const": PROFILE}, symbol={"type": "string", "pattern": "^[A-Za-z0-9][A-Za-z0-9.-]{0,19}$"},
        product={"const": "stock"}, model_profile={"const": "oil_gas"},
        overrides=dict(type="array", minItems=1, maxItems=1, items=item), tail_policy={"const": TAIL},
    )}


def export_schema(version="xborder.export/1"):
    if version == "xborder.export/3":
        from .export_fund_schema import fund_schema
        return fund_schema()
    schema = json.loads(schema_bytes())
    if version == "xborder.export/1":
        return schema
    if version != V2:
        raise ValueError(f"Unknown export schema {version}")
    text = dict(type="string", minLength=1)
    price = dict(type="number", minimum=0)
    positive = dict(type="number", exclusiveMinimum=0)
    day = {"$ref": "#/$defs/date"}
    row = _closed(
        field={"const": FIELD}, scenario={"enum": SCENARIOS}, period={"const": PERIOD},
        period_start=day, period_end=day, unit={"const": UNIT}, original_value=price,
        requested_value=price, effective_value=price, anchor_value=positive, anchor_period=text,
        anchor_source=text, anchor_ref=text, conversion_factor=price, conversion_basis={"const": CONVERSION},
        cash_reference_price=positive, raw_ref=text,
    )
    audit = _closed(
        profile_schema={"const": PROFILE}, profile_hash=dict(type="string", pattern="^[0-9a-f]{64}$"),
        requested=profile_schema(), model_id={"const": "oil_gas"}, model_version=text,
        effective_overrides=dict(type="array", minItems=3, uniqueItems=True, items=row,
                                 allOf=[{"contains": {"properties": {"scenario": {"const": s}}}}
                                        for s in SCENARIOS]),
        tail_policy={"const": TAIL}, warnings=dict(type="array", minItems=1, items=text),
    )
    schema["title"] = "XBorder export v2 · oil_gas"
    schema["properties"].update(schema={"const": V2}, product={"const": "stock"}, profile_audit=audit)
    schema["required"].append("profile_audit")
    stock = schema["$defs"]["stock"]
    stock["properties"].update(profile={"const": "oil_gas"}, model_version=text)
    for name in ("profile", "model_version"):
        if name not in stock["required"]:
            stock["required"].append(name)
    return schema


def capabilities():
    from .model_specs import version
    from .workbench import digest

    schemas = {PROFILE: profile_schema(), V2: export_schema(V2)}
    from .export_grid import SCHEMA as GRID
    return dict(capability_version=1, producer_version=__version__, profile_schema=PROFILE,
                capabilities={"scenario_grid": GRID, "profile_envelope_sha256": True},
                export_schema=V2, product="stock", model_profile="oil_gas", model_version=version(),
                field=FIELD, unit=UNIT, scenarios=SCENARIOS, mode="absolute", period=PERIOD,
                source="user_explicit", tail_policy=TAIL, minimum=0, finite=True,
                constraint_source="oil_reserves.project_oil + xborder.profile/1",
                schemas=schemas, schema_sha256={k: digest(v) for k, v in schemas.items()})


def export_validator(version="xborder.export/1"):
    """Fail closed if the installed format checker would silently accept bad dates."""
    try:
        from jsonschema import Draft202012Validator, FormatChecker
    except ImportError as exc:
        raise RuntimeError("XBorder export requires jsonschema[format]>=4.23,<5") from exc

    checker = FormatChecker()
    for name, valid, invalid in (
        ("date", "2026-02-28", "2026-02-30"),
        ("date-time", "2026-02-28T00:00:00Z", "2026-02-30T00:00:00Z"),
    ):
        if not checker.conforms(valid, name) or checker.conforms(invalid, name):
            raise RuntimeError(f"XBorder export requires working {name} format validation")

    schema = profile_schema() if version == PROFILE else export_schema(version)
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=checker)
