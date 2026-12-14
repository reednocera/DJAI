#!/bin/bash
set -eu
cd "$(dirname "$0")"
echo 'Sign in to GitHub to allow Cuebranch to download private releases from reednocera/DJAI.'
echo 'This uses the official GitHub CLI. Your songs stay on this Mac.'
../Helpers/gh auth login --hostname github.com --git-protocol https --web --skip-ssh-key
echo 'Connected. Return to Cuebranch and choose Check for Updates.'
