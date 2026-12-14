"""The one list of countries and their states or regions.

A country or state is always CHOSEN from this list, never typed: company registration, the
professional-tax state, the statutory-rate write routes and the holiday import all read it.
Spelling is canonical here; `canonical_state` matches an input to it, ignoring case and
surrounding spaces.
"""

from typing import Any

COUNTRY_REGIONS_MAP: dict[str, dict[str, Any]] = {
    "IN": {
        "name": "India",
        "currency": "INR",
        "timezone": "Asia/Kolkata",
        "number_locale": "en-IN",
        "date_format": "DD/MM/YYYY",
        "states": [
            # 28 States
            "Andhra Pradesh",
            "Arunachal Pradesh",
            "Assam",
            "Bihar",
            "Chhattisgarh",
            "Goa",
            "Gujarat",
            "Haryana",
            "Himachal Pradesh",
            "Jharkhand",
            "Karnataka",
            "Kerala",
            "Madhya Pradesh",
            "Maharashtra",
            "Manipur",
            "Meghalaya",
            "Mizoram",
            "Nagaland",
            "Odisha",
            "Punjab",
            "Rajasthan",
            "Sikkim",
            "Tamil Nadu",
            "Telangana",
            "Tripura",
            "Uttar Pradesh",
            "Uttarakhand",
            "West Bengal",
            # 8 Union Territories
            "Andaman and Nicobar Islands",
            "Chandigarh",
            "Dadra and Nagar Haveli and Daman and Diu",
            "Delhi (NCT)",
            "Jammu and Kashmir",
            "Ladakh",
            "Lakshadweep",
            "Puducherry",
        ],
    },
    "US": {
        "name": "United States",
        "currency": "USD",
        "timezone": "America/New_York",
        "number_locale": "en-US",
        "date_format": "MM/DD/YYYY",
        "states": [
            "Alabama",
            "Alaska",
            "Arizona",
            "Arkansas",
            "California",
            "Colorado",
            "Connecticut",
            "Delaware",
            "District of Columbia",
            "Florida",
            "Georgia",
            "Hawaii",
            "Idaho",
            "Illinois",
            "Indiana",
            "Iowa",
            "Kansas",
            "Kentucky",
            "Louisiana",
            "Maine",
            "Maryland",
            "Massachusetts",
            "Michigan",
            "Minnesota",
            "Mississippi",
            "Missouri",
            "Montana",
            "Nebraska",
            "Nevada",
            "New Hampshire",
            "New Jersey",
            "New Mexico",
            "New York",
            "North Carolina",
            "North Dakota",
            "Ohio",
            "Oklahoma",
            "Oregon",
            "Pennsylvania",
            "Rhode Island",
            "South Carolina",
            "South Dakota",
            "Tennessee",
            "Texas",
            "Utah",
            "Vermont",
            "Virginia",
            "Washington",
            "West Virginia",
            "Wisconsin",
            "Wyoming",
        ],
    },
    "GB": {
        "name": "United Kingdom",
        "currency": "GBP",
        "timezone": "Europe/London",
        "number_locale": "en-GB",
        "date_format": "DD/MM/YYYY",
        "states": [
            "England",
            "Scotland",
            "Wales",
            "Northern Ireland",
        ],
    },
    "AE": {
        "name": "United Arab Emirates",
        "currency": "AED",
        "timezone": "Asia/Dubai",
        "number_locale": "en-AE",
        "date_format": "DD/MM/YYYY",
        "states": [
            "Abu Dhabi",
            "Dubai",
            "Sharjah",
            "Ajman",
            "Umm Al Quwain",
            "Ras Al Khaimah",
            "Fujairah",
        ],
    },
    "SG": {
        "name": "Singapore",
        "currency": "SGD",
        "timezone": "Asia/Singapore",
        "number_locale": "en-SG",
        "date_format": "DD/MM/YYYY",
        "states": [
            "Central Region",
            "East Region",
            "North Region",
            "North-East Region",
            "West Region",
            "National (All Singapore)",
        ],
    },
    "CA": {
        "name": "Canada",
        "currency": "CAD",
        "timezone": "America/Toronto",
        "number_locale": "en-CA",
        "date_format": "YYYY-MM-DD",
        "states": [
            # 10 Provinces
            "Alberta",
            "British Columbia",
            "Manitoba",
            "New Brunswick",
            "Newfoundland and Labrador",
            "Nova Scotia",
            "Ontario",
            "Prince Edward Island",
            "Quebec",
            "Saskatchewan",
            # 3 Territories
            "Northwest Territories",
            "Nunavut",
            "Yukon",
        ],
    },
    "AU": {
        "name": "Australia",
        "currency": "AUD",
        "timezone": "Australia/Sydney",
        "number_locale": "en-AU",
        "date_format": "DD/MM/YYYY",
        "states": [
            # 6 States
            "New South Wales",
            "Queensland",
            "South Australia",
            "Tasmania",
            "Victoria",
            "Western Australia",
            # 2 Internal Territories
            "Australian Capital Territory",
            "Northern Territory",
        ],
    },
}

#: Every country of ISO 3166-1 (alpha-2 code: English short name). A person's nationality is
#: chosen from this list (work prompt 32): a UAE company employs nationals of many countries
#: that have no regional data above. The countries above are the ones a COMPANY can be in.
ISO_COUNTRIES: dict[str, str] = {
    "AD": "Andorra",
    "AE": "United Arab Emirates",
    "AF": "Afghanistan",
    "AG": "Antigua and Barbuda",
    "AI": "Anguilla",
    "AL": "Albania",
    "AM": "Armenia",
    "AO": "Angola",
    "AQ": "Antarctica",
    "AR": "Argentina",
    "AS": "American Samoa",
    "AT": "Austria",
    "AU": "Australia",
    "AW": "Aruba",
    "AX": "Åland Islands",
    "AZ": "Azerbaijan",
    "BA": "Bosnia and Herzegovina",
    "BB": "Barbados",
    "BD": "Bangladesh",
    "BE": "Belgium",
    "BF": "Burkina Faso",
    "BG": "Bulgaria",
    "BH": "Bahrain",
    "BI": "Burundi",
    "BJ": "Benin",
    "BL": "Saint Barthélemy",
    "BM": "Bermuda",
    "BN": "Brunei Darussalam",
    "BO": "Bolivia",
    "BQ": "Bonaire, Sint Eustatius and Saba",
    "BR": "Brazil",
    "BS": "Bahamas",
    "BT": "Bhutan",
    "BV": "Bouvet Island",
    "BW": "Botswana",
    "BY": "Belarus",
    "BZ": "Belize",
    "CA": "Canada",
    "CC": "Cocos (Keeling) Islands",
    "CD": "Congo, Democratic Republic of the",
    "CF": "Central African Republic",
    "CG": "Congo",
    "CH": "Switzerland",
    "CI": "Côte d'Ivoire",
    "CK": "Cook Islands",
    "CL": "Chile",
    "CM": "Cameroon",
    "CN": "China",
    "CO": "Colombia",
    "CR": "Costa Rica",
    "CU": "Cuba",
    "CV": "Cabo Verde",
    "CW": "Curaçao",
    "CX": "Christmas Island",
    "CY": "Cyprus",
    "CZ": "Czechia",
    "DE": "Germany",
    "DJ": "Djibouti",
    "DK": "Denmark",
    "DM": "Dominica",
    "DO": "Dominican Republic",
    "DZ": "Algeria",
    "EC": "Ecuador",
    "EE": "Estonia",
    "EG": "Egypt",
    "EH": "Western Sahara",
    "ER": "Eritrea",
    "ES": "Spain",
    "ET": "Ethiopia",
    "FI": "Finland",
    "FJ": "Fiji",
    "FK": "Falkland Islands (Malvinas)",
    "FM": "Micronesia",
    "FO": "Faroe Islands",
    "FR": "France",
    "GA": "Gabon",
    "GB": "United Kingdom",
    "GD": "Grenada",
    "GE": "Georgia",
    "GF": "French Guiana",
    "GG": "Guernsey",
    "GH": "Ghana",
    "GI": "Gibraltar",
    "GL": "Greenland",
    "GM": "Gambia",
    "GN": "Guinea",
    "GP": "Guadeloupe",
    "GQ": "Equatorial Guinea",
    "GR": "Greece",
    "GS": "South Georgia and the South Sandwich Islands",
    "GT": "Guatemala",
    "GU": "Guam",
    "GW": "Guinea-Bissau",
    "GY": "Guyana",
    "HK": "Hong Kong",
    "HM": "Heard Island and McDonald Islands",
    "HN": "Honduras",
    "HR": "Croatia",
    "HT": "Haiti",
    "HU": "Hungary",
    "ID": "Indonesia",
    "IE": "Ireland",
    "IL": "Israel",
    "IM": "Isle of Man",
    "IN": "India",
    "IO": "British Indian Ocean Territory",
    "IQ": "Iraq",
    "IR": "Iran",
    "IS": "Iceland",
    "IT": "Italy",
    "JE": "Jersey",
    "JM": "Jamaica",
    "JO": "Jordan",
    "JP": "Japan",
    "KE": "Kenya",
    "KG": "Kyrgyzstan",
    "KH": "Cambodia",
    "KI": "Kiribati",
    "KM": "Comoros",
    "KN": "Saint Kitts and Nevis",
    "KP": "Korea, Democratic People's Republic of",
    "KR": "Korea, Republic of",
    "KW": "Kuwait",
    "KY": "Cayman Islands",
    "KZ": "Kazakhstan",
    "LA": "Lao People's Democratic Republic",
    "LB": "Lebanon",
    "LC": "Saint Lucia",
    "LI": "Liechtenstein",
    "LK": "Sri Lanka",
    "LR": "Liberia",
    "LS": "Lesotho",
    "LT": "Lithuania",
    "LU": "Luxembourg",
    "LV": "Latvia",
    "LY": "Libya",
    "MA": "Morocco",
    "MC": "Monaco",
    "MD": "Moldova",
    "ME": "Montenegro",
    "MF": "Saint Martin (French part)",
    "MG": "Madagascar",
    "MH": "Marshall Islands",
    "MK": "North Macedonia",
    "ML": "Mali",
    "MM": "Myanmar",
    "MN": "Mongolia",
    "MO": "Macao",
    "MP": "Northern Mariana Islands",
    "MQ": "Martinique",
    "MR": "Mauritania",
    "MS": "Montserrat",
    "MT": "Malta",
    "MU": "Mauritius",
    "MV": "Maldives",
    "MW": "Malawi",
    "MX": "Mexico",
    "MY": "Malaysia",
    "MZ": "Mozambique",
    "NA": "Namibia",
    "NC": "New Caledonia",
    "NE": "Niger",
    "NF": "Norfolk Island",
    "NG": "Nigeria",
    "NI": "Nicaragua",
    "NL": "Netherlands",
    "NO": "Norway",
    "NP": "Nepal",
    "NR": "Nauru",
    "NU": "Niue",
    "NZ": "New Zealand",
    "OM": "Oman",
    "PA": "Panama",
    "PE": "Peru",
    "PF": "French Polynesia",
    "PG": "Papua New Guinea",
    "PH": "Philippines",
    "PK": "Pakistan",
    "PL": "Poland",
    "PM": "Saint Pierre and Miquelon",
    "PN": "Pitcairn",
    "PR": "Puerto Rico",
    "PS": "Palestine, State of",
    "PT": "Portugal",
    "PW": "Palau",
    "PY": "Paraguay",
    "QA": "Qatar",
    "RE": "Réunion",
    "RO": "Romania",
    "RS": "Serbia",
    "RU": "Russian Federation",
    "RW": "Rwanda",
    "SA": "Saudi Arabia",
    "SB": "Solomon Islands",
    "SC": "Seychelles",
    "SD": "Sudan",
    "SE": "Sweden",
    "SG": "Singapore",
    "SH": "Saint Helena, Ascension and Tristan da Cunha",
    "SI": "Slovenia",
    "SJ": "Svalbard and Jan Mayen",
    "SK": "Slovakia",
    "SL": "Sierra Leone",
    "SM": "San Marino",
    "SN": "Senegal",
    "SO": "Somalia",
    "SR": "Suriname",
    "SS": "South Sudan",
    "ST": "Sao Tome and Principe",
    "SV": "El Salvador",
    "SX": "Sint Maarten (Dutch part)",
    "SY": "Syrian Arab Republic",
    "SZ": "Eswatini",
    "TC": "Turks and Caicos Islands",
    "TD": "Chad",
    "TF": "French Southern Territories",
    "TG": "Togo",
    "TH": "Thailand",
    "TJ": "Tajikistan",
    "TK": "Tokelau",
    "TL": "Timor-Leste",
    "TM": "Turkmenistan",
    "TN": "Tunisia",
    "TO": "Tonga",
    "TR": "Türkiye",
    "TT": "Trinidad and Tobago",
    "TV": "Tuvalu",
    "TW": "Taiwan",
    "TZ": "Tanzania",
    "UA": "Ukraine",
    "UG": "Uganda",
    "UM": "United States Minor Outlying Islands",
    "US": "United States",
    "UY": "Uruguay",
    "UZ": "Uzbekistan",
    "VA": "Holy See",
    "VC": "Saint Vincent and the Grenadines",
    "VE": "Venezuela",
    "VG": "Virgin Islands (British)",
    "VI": "Virgin Islands (U.S.)",
    "VN": "Viet Nam",
    "VU": "Vanuatu",
    "WF": "Wallis and Futuna",
    "WS": "Samoa",
    "YE": "Yemen",
    "YT": "Mayotte",
    "ZA": "South Africa",
    "ZM": "Zambia",
    "ZW": "Zimbabwe",
}


def canonical_nationality(value: str | None) -> str | None:
    """The upper-case ISO code when `value` is a country of the ISO list, else None."""
    code = (value or "").strip().upper()
    return code if code in ISO_COUNTRIES else None


def nationality_options() -> list[dict[str, str]]:
    """The nationality choices for a form, sorted by name."""
    return [
        {"code": code, "name": name}
        for code, name in sorted(ISO_COUNTRIES.items(), key=lambda kv: kv[1])
    ]


from app.core.payroll_packs import PACKS  # noqa: E402

# A country is added here only when its statutory tables (statutory_rates, pt_slabs, tax_slabs)
# hold rows with official sources. Every other country can be chosen for a company, but a
# payroll run or employee bank details for it are refused until it is ready.
# Since work prompt 27 this is the set of countries with a payroll pack
# (app/core/payroll_packs.py): India, and the United Arab Emirates.
PAYROLL_READY_COUNTRIES: frozenset[str] = frozenset(PACKS)

COUNTRY_STATUTORY_SCHEMES_MAP: dict[str, list[str]] = {
    "IN": ["epf", "esi"],
    "US": ["fica_ss", "fica_med", "futa"],
    "GB": ["nic", "ae_pension"],
    "SG": ["cpf", "shg"],
    "CA": ["cpp", "ei"],
    "AU": ["super", "medicare"],
    "AE": ["gpssa", "eosb"],
}

DEFAULT_COUNTRY = "IN"


def allowed_country_codes() -> str:
    """The codes, sorted and comma-separated, for an error message."""
    return ", ".join(sorted(COUNTRY_REGIONS_MAP))


def canonical_country(value: str | None) -> str | None:
    """The upper-case code when `value` is a listed country (case and spaces ignored), else None."""
    code = (value or "").strip().upper()
    return code if code in COUNTRY_REGIONS_MAP else None


def country_name(code: str) -> str:
    entry = COUNTRY_REGIONS_MAP.get(code)
    return entry["name"] if entry else code


#: The locale settings a NEW company starts with (work prompt 34). They come from its
#: country; a company created before keeps whatever it had (moving a company's time zone
#: would move its attendance days).
LOCALE_DEFAULT_KEYS: dict[str, str] = {
    "locale.timezone": "timezone",
    "locale.date_format": "date_format",
}


def country_currency(code: str | None) -> str | None:
    """The ISO 4217 currency a company in this country is paid in (None off the list)."""
    entry = COUNTRY_REGIONS_MAP.get((code or "").strip().upper())
    return entry.get("currency") if entry else None


def number_locale(code: str | None) -> str | None:
    """WP34: the BCP 47 locale a screen groups this country's numbers with (e.g. Indian
    grouping for India). The browser's formatter applies it; the screens hold no list."""
    entry = COUNTRY_REGIONS_MAP.get((code or "").strip().upper())
    return entry.get("number_locale") if entry else None


def locale_defaults(code: str | None) -> dict[str, str]:
    """The country's starting value for each locale setting, by setting key ({} for a
    country not on the list)."""
    entry = COUNTRY_REGIONS_MAP.get((code or "").strip().upper())
    if entry is None:
        return {}
    return {key: entry[field] for key, field in LOCALE_DEFAULT_KEYS.items() if field in entry}


def is_payroll_ready(code: str) -> bool:
    # Asked of the packs themselves, so a country is ready exactly when it has one.
    return code in PACKS


def canonical_state(country: str, value: str | None) -> str | None:
    """The canonical spelling of `value` among the states of `country`, else None."""
    entry = COUNTRY_REGIONS_MAP.get(country)
    if entry is None:
        return None
    wanted = (value or "").strip().lower()
    return next((s for s in entry["states"] if s.lower() == wanted), None)
