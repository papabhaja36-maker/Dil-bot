import os

# =============================================
# CONFIG - Environment Variables se aayenge
# Render me set karein, GitHub pe mat daalo!
# =============================================

BOT_TOKEN = os.environ.get("BOT_TOKEN", "")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
SUPABASE_URL = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")

# Channels jo join karni hain
REQUIRED_CHANNELS = [
    {"name": "BLACK DEVIL", "username": "@BLACK_DEVIL_z_x", "link": "https://t.me/BLACK_DEVIL_z_x"},
    {"name": "SNYPER DEVIL", "username": "@SNYPER_DEVIL",   "link": "https://t.me/SNYPER_DEVIL"},
    {"name": "PAGEL ZONE",   "username": "@PAGEL_ZONE",     "link": "https://t.me/PAGEL_ZONE"},
    {"name": "PAGEL D2",     "username": "@pagel_D2",       "link": "https://t.me/pagel_D2"},
]

# Refer reward
REFER_REWARD = 0.50

# Withdraw limits
MIN_WITHDRAW = 10.00
MAX_WITHDRAW = 5000.00
