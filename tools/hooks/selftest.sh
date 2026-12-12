#!/bin/sh
# Automated proof for AC1, AC4, AC5, AC6, AC10. Runs inside the tools container:
#   docker compose run --rm tools sh tools/hooks/selftest.sh
# Hook checks run in a throwaway git repo under /tmp; the real repo is never touched.
# The fake secret is assembled at runtime so it never exists in our tree or history.
fails=0
pass() { echo "PASS  $1"; }
fail() { echo "FAIL  $1"; fails=$((fails + 1)); }
check() { # check <name> <command...>
  name="$1"; shift
  if "$@" >/dev/null 2>&1; then pass "$name"; else fail "$name"; fi
}
check_not() { # check_not <name> <command...>  (command must fail)
  name="$1"; shift
  if "$@" >/dev/null 2>&1; then fail "$name"; else pass "$name"; fi
}

repo=$(pwd)

# AC1: top-level layout
for p in frontend backend api docs README.md .gitignore .env.example .editorconfig; do
  check "AC1 exists: $p" test -e "$p"
done

# AC6: ignore rules (git check-ignore works with paths that do not exist)
for p in .env frontend/node_modules/x backend/__pycache__/x frontend/dist/x .vercel/x; do
  check "AC6 ignored: $p" git check-ignore -q "$p"
done
check_not "AC6 not ignored: .env.example" git check-ignore -q .env.example
check_not "AC6 .env.example has no AKIA key" grep -Eq 'AKIA[A-Z2-7]{16}' .env.example

# B1: hooks that bootstrap a shared environment must run serially
for id in eslint prettier ruff-check ruff-format; do
  if grep -A8 -E -- "- id: $id\$" .pre-commit-config.yaml | grep -q "require_serial: true"; then pass "serial: $id"; else fail "serial: $id"; fi
done

# AC10: Makefile targets <-> make help <-> README rows
targets=$(grep -E '^[a-z][a-z0-9-]*:' Makefile | cut -d: -f1)
for t in $targets; do
  check "AC10 help lists: $t" grep -Eq "^[[:space:]]+@echo[[:space:]]+make $t([[:space:]]|\$)" Makefile
  check "AC10 README row: $t" grep -q "^| \`make $t\` |" README.md
done
for t in $(grep -oE '^\| `make [a-z][a-z0-9-]*`' README.md | sed -E 's/^\| `make (.*)`/\1/'); do
  if echo "$targets" | grep -qx "$t"; then pass "AC10 README target exists: $t"; else fail "AC10 README target exists: $t"; fi
done

# Throwaway repo for the hook checks (AC4, AC5)
tmp=$(mktemp -d /tmp/selftest.XXXXXX)
cp .pre-commit-config.yaml .gitleaks.toml "$tmp"/
mkdir -p "$tmp/tools"
cp -r tools/hooks "$tmp/tools/hooks"
cd "$tmp" || exit 1
git init -q .
git config user.email selftest@example.invalid
git config user.name selftest
echo "hello" > readme.txt
git add . && git -c core.hooksPath=/dev/null commit -q -m "chore: initial"

# AC4: a staged AWS-style key is rejected by the gitleaks hook (key built at runtime)
suffix=$(tr -dc 'A-Z2-7' < /dev/urandom | head -c 16)
printf 'aws_access_key_id = "%s%s"\n' "AKIA" "$suffix" > secret.txt
git add secret.txt
out=$(pre-commit run --hook-stage pre-commit 2>&1); rc=$?
if [ $rc -ne 0 ] && echo "$out" | grep -qE '^gitleaks.*Failed'; then pass "AC4 gitleaks rejects staged fake key"; else fail "AC4 gitleaks rejects staged fake key"; echo "$out"; fi
git reset -q; rm -f secret.txt

# AC4 control: a clean staged file passes
echo "just text" > clean.txt
git add clean.txt
if pre-commit run --hook-stage pre-commit >/dev/null 2>&1; then pass "AC4 clean staged file accepted"; else fail "AC4 clean staged file accepted"; fi
git reset -q; rm -f clean.txt

# AC4 via the real shim logic with git commit -a (temporary index). The docker call
# is stripped from the shim so the same GIT_INDEX_FILE rewrite runs in-container.
sed '/docker info/d;s/docker compose run --rm -T -e GIT_INDEX_FILE tools //' "$repo/tools/git-hooks/pre-commit" > .git/hooks/pre-commit
chmod +x .git/hooks/pre-commit
printf 'aws_access_key_id = "%s%s"\n' "AKIA" "$suffix" > readme.txt
if git commit -q -a -m "feat: add x" >/dev/null 2>&1; then fail "AC4 git commit -a rejects fake key"; else pass "AC4 git commit -a rejects fake key"; fi
git checkout -q -- readme.txt
echo "more" >> readme.txt
if git commit -q -a -m "feat: add x" >/dev/null 2>&1; then pass "AC4 git commit -a accepts clean change"; else fail "AC4 git commit -a accepts clean change"; fi
rm -f .git/hooks/pre-commit

# AC5: Conventional Commit messages
echo "stuff" > msg.txt
if pre-commit run --hook-stage commit-msg --commit-msg-filename msg.txt >/dev/null 2>&1; then fail "AC5 rejects 'stuff'"; else pass "AC5 rejects 'stuff'"; fi
echo "feat: add x" > msg.txt
if pre-commit run --hook-stage commit-msg --commit-msg-filename msg.txt >/dev/null 2>&1; then pass "AC5 accepts 'feat: add x'"; else fail "AC5 accepts 'feat: add x'"; fi

cd "$repo" && rm -rf "$tmp"
if [ $fails -ne 0 ]; then echo "selftest: $fails FAILED"; exit 1; fi
echo "selftest: all checks passed"
