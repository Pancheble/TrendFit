#!/bin/bash
# git-guardrails-claude-code 스킬의 스크립트에서 두 곳을 고쳤다. 나머지는 스킬 기본값 그대로다.
# - push: 일반 push는 허용하고 강제 push만 막는다.
# - 브랜치 강제 삭제: 막지 않는다. 스쿼시 머지된 로컬 브랜치를 에이전트가 지울 수 있게
#   2026-12-21에 @Pancheble이 그 줄을 뺐다.

INPUT=$(cat)
COMMAND=$(echo "$INPUT" | jq -r '.tool_input.command')

DANGEROUS_PATTERNS=(
  "git push[^;&|]*( -f( |$)| --force| \+[^ ])"
  "git reset --hard"
  "git clean -fd"
  "git clean -f"
  "git checkout \."
  "git restore \."
  "reset --hard"
)

for pattern in "${DANGEROUS_PATTERNS[@]}"; do
  if echo "$COMMAND" | grep -qE "$pattern"; then
    echo "BLOCKED: '$COMMAND' matches dangerous pattern '$pattern'. The user has prevented you from doing this." >&2
    exit 2
  fi
done

exit 0
