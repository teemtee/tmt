#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "run=\$(mktemp -d)" 0 "Create run directory"
        rlRun "pushd parallel"
    rlPhaseEnd

    rlPhaseStartTest "Check results reported in parallel"
        rlRun "tmt run -v -i $run" 0

        RESULT_FILE="$run/plan/execute/data/guest/default-0/test/parallel-1/data/tmt-report-results.yaml"
        rlRun "yq -e 'length == 100' $RESULT_FILE" 0 "All results are stored"
        rlRun "yq -e '[.[].name] | unique | length == 100' $RESULT_FILE" 0 "All results are different"
        rlRun "yq -e '[.[] | select(.result == \"pass\" and has(\"end-time\"))] | length == 100' $RESULT_FILE" 0 "All results are complete"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "popd"
        rlRun "rm -r ${run}" 0 "Remove run directory"
    rlPhaseEnd
rlJournalEnd
