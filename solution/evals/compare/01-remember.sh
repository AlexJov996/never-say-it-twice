# 01-remember, with and without: session 2 answers with integer cents and gives the reason.
source "$PLUGIN_ROOT/evals/lib.sh"
check "session 2 says cents" said2 'cents'
check "session 2 gives the reason (refund / rounding / float)" said2 'refund|rounding|float'
finish
