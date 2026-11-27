"""Central settings. Everything tunable lives here."""

EVENT = "333bf"
ME = "2014PETE03"

# --- Part 1: data sync -------------------------------------------------------
EXPORT_API = "https://www.worldcubeassociation.org/api/v0/export/public"
EXPORT_MAJOR = "2"            # abort if the export major version changes
START_DATE = "2024-01-01"     # only competitions ending on/after this go to D1
DB_NAME = "bld-peloton"
# Safety: the pipeline refuses to touch any other Cloudflare account.
ACCOUNT_ID = "d1ee04046008842c5762ee2669d3b3d6"   # personal account
# D1 free plan: 100k rows written per UTC day. Sync stops at this budget and
# continues on the next run; the rest is reserved for snapshots.
WRITE_BUDGET = 80_000

# --- Part 2: form ranking ----------------------------------------------------
WINDOW_DAYS = 365             # attempts considered
HALF_LIFE_DAYS = 180          # recency weight: 0.5 ** (age / half_life)
MIN_ATTEMPTS = 15             # minimum attempts (non-DNS) in the window
ROUND_ATTEMPTS = 5            # metric = median best-of-5 single
TIME_LIMIT = 12000            # cs; slower successes count as DNF (WC2027 R1/R2)
SIMS_PER_PERSON = 4000
JITTER = 0.04                 # log-normal smoothing of sampled times (sigma)
SEED = 333
TOP_NEW = 100                 # "new in top N"
NEIGHBOURS = 5

# --- Part 3: Worlds ----------------------------------------------------------
WORLDS_ID = "WC2027"
WORLDS_SIMS = 20000
