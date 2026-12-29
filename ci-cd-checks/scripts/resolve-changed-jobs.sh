#!/bin/bash
# resolve-changed-jobs.sh
#
# Detects which jobs/<model> folders changed in a PR or merge.
# Sets the JOB_DIRS array and JOB_DIR_COUNT for downstream steps.

set -eu

# Determine the base commit for comparison
if [[ -n "${BITBUCKET_PR_DESTINATION_COMMIT:-}" ]]; then
    BASE_COMMIT="$BITBUCKET_PR_DESTINATION_COMMIT"
elif [[ -n "${GITHUB_BASE_REF:-}" ]]; then
    # GitHub Actions: compare against the base branch
    BASE_COMMIT="origin/$GITHUB_BASE_REF"
else
    # Default: compare against the first parent (for merges)
    BASE_COMMIT="HEAD~1"
fi

CHANGED_FILES=$(git diff --name-only "$BASE_COMMIT" 2>/dev/null || git diff --name-only HEAD~1)

JOB_DIRS=()
while IFS= read -r file; do
    if [[ "$file" == jobs/* ]]; then
        # Extract the top-level job folder
        job_dir=$(echo "$file" | cut -d/ -f1-2)
        if [[ -d "$job_dir" ]]; then
            JOB_DIRS+=("$job_dir")
        fi
    fi
done <<< "$CHANGED_FILES"

# Deduplicate
JOB_DIRS=($(printf "%s\n" "${JOB_DIRS[@]}" | sort -u))
JOB_DIR_COUNT=${#JOB_DIRS[@]}

export JOB_DIRS JOB_DIR_COUNT

echo "Changed model folders: ${JOB_DIR_COUNT}"
for dir in "${JOB_DIRS[@]}"; do
    echo "  - $dir"
done
