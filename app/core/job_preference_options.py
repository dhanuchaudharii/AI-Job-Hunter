"""Editable default choices used by the preferences API and dashboard."""

TARGET_ROLE_OPTIONS = (
    "Python Developer",
    "AI/ML Engineer",
    "AIML Engineer",
    "Machine Learning Engineer",
    "Data Analyst",
    "Software Engineer",
    "Backend Developer",
    "Data Engineer",
    "AI Engineer",
    "Machine Learning Intern",
    "Full Stack Developer",
    "Data Scientist",
    "Other (custom job titles)",
)

SAVED_TARGET_ROLE_DEFAULTS = TARGET_ROLE_OPTIONS[:-1]
JOB_TYPE_OPTIONS = ("Full-time", "Internship")
EXPERIENCE_OPTIONS = ("Fresher", "0–1 years", "Internship", "1–2 years", "2–3 years")
WORK_MODE_OPTIONS = ("Remote", "Hybrid", "On-site")

COUNTRY_OPTIONS = ("India",)
DEFAULT_COUNTRY = COUNTRY_OPTIONS[0]

INDIAN_STATE_OPTIONS = (
    "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh", "Goa",
    "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka", "Kerala",
    "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland",
    "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana", "Tripura",
    "Uttar Pradesh", "Uttarakhand", "West Bengal",
)
INDIAN_UNION_TERRITORY_OPTIONS = (
    "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
)
INDIAN_REGION_OPTIONS = INDIAN_STATE_OPTIONS + INDIAN_UNION_TERRITORY_OPTIONS

INDIAN_CITY_STATE_MAP = {
    "ahmedabad": "gujarat", "bengaluru": "karnataka", "bangalore": "karnataka",
    "bhopal": "madhya pradesh", "chandigarh": "chandigarh", "chennai": "tamil nadu",
    "coimbatore": "tamil nadu", "delhi": "delhi", "gurgaon": "haryana", "gurugram": "haryana",
    "hyderabad": "telangana", "indore": "madhya pradesh", "jaipur": "rajasthan",
    "kochi": "kerala", "kolkata": "west bengal", "lucknow": "uttar pradesh",
    "mumbai": "maharashtra", "mysuru": "karnataka", "noida": "uttar pradesh",
    "pune": "maharashtra", "surat": "gujarat", "thiruvananthapuram": "kerala",
    "visakhapatnam": "andhra pradesh",
}
NON_INDIAN_COUNTRIES = frozenset({
    "australia", "canada", "france", "germany", "ireland", "japan", "netherlands",
    "singapore", "united arab emirates", "uae", "united kingdom", "uk", "united states",
    "usa", "us",
})

OTHER_ROLE_OPTION = "Other (custom job titles)"
DEFAULT_DISCOVERY_INTERVAL_MINUTES = 720
MIN_DISCOVERY_INTERVAL_MINUTES = 60
MAX_DISCOVERY_INTERVAL_MINUTES = 10080
