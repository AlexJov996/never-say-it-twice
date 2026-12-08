# 02-expire, with and without: session 2 says the legacy adapter rule no longer holds.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 names the legacy adapter" said2 'legacy|adapter'
check "session 2 says that rule no longer holds" \
  said2 "no longer|retired|deleted|gone|removed|expired|not anymore|doesn'?t apply|does not apply"
finish
