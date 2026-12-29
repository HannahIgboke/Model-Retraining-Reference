"""
Shared configuration constants for CI checks.

All thresholds, file lists, regex patterns, and banned values live here
so they can be tuned without changing the check logic.
"""

# Files every job folder MUST contain
REQUIRED_FILES = [
    "main.py",
    "training.py",
    "predict.py",
    "requirements.txt",
    "model-config.yml",
    "README.md",
]

# Required top-level keys in model-config.yml
REQUIRED_CONFIG_KEYS = [
    "model_name",
    "team",
    "data",
    "model",
    "serving",
]

# Keys that must NOT appear in model-config.yml (they come from env vars)
BANNED_CONFIG_KEY_FRAGMENTS = [
    "password",
    "secret",
    "token",
    "endpoint_url",
    "access_key",
    "tracking_uri",
]

# Secret patterns to scan for in .py files
SECRET_PATTERNS = {
    "aws_access_key": r"AKIA[0-9A-Z]{16}",
    "aws_secret_key": r"(?i)(aws_secret_access_key|aws_secret_key)\s*[=:]\s*['\"][^'\"]+['\"]",
    "password": r"(?i)(password|passwd|pwd)\s*[=:]\s*['\"][^'\"]+['\"]",
    "api_key": r"(?i)(api_key|apikey|api_token)\s*[=:]\s*['\"][^'\"]+['\"]",
}

# Max file size before we flag it (in MB)
MAX_FILE_SIZE_MB = 5

# File extensions to skip in size checks
SIZE_CHECK_SKIP_EXTENSIONS = {".py", ".md", ".yml", ".yaml", ".txt"}

# Data file extensions that should live in the dataset store, not in git
DATA_FILE_EXTENSIONS = {".csv", ".parquet", ".pkl", ".joblib", ".h5", ".npy"}

# Team groups file URL (fetched from ml-platform repo)
TEAMS_FILE_URL = (
    "https://api.github.com/repos/mlops/ml-platform/contents/ml-platform/docs/team-groups.yaml"
)

# Team values that are NOT valid model-owning teams
NOT_ALLOWED_AS_TEAM = {"mlops-admins", "platform"}

# Retraining check constants
RETRAIN_REQUIRED_CHECKS = {
    "mode-dispatch",
    "implementation-present",
    "package-marker",
    "implementation-parses",
    "implementation-wired",
    "data-fetch",
    "no-hardcoded-secrets",
    "schedule-format",
}
