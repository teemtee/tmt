#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "PROVISION_HOW=${PROVISION_HOW:-virtual}"
        rlRun "run=\$(mktemp -d -p /var/tmp)" 0 "Create run directory"
        rlRun "set -o pipefail"
        rlRun "pushd out-of-band-reboot"
    rlPhaseEnd

    rlPhaseStartTest "Reconnect after an out-of-band reboot ($PROVISION_HOW)"
        rlRun -s "tmt -vvv -ddd run --scratch -i $run -a provision -h $PROVISION_HOW"
        rlAssertGrep "SSH master process .* has been terminated unexpectedly" "$rlRun_LOG"
        rlAssertGrep "'try_whoami' still pending" "$rlRun_LOG"
        rlAssertGrep "'try_whoami' finished successfully" "$rlRun_LOG"

        rlRun "inner_test=$run/plan/execute/data/guest/default-0/test-1/output.txt"
        rlLogInfo "Inner test output:"
        rlLogInfo "$(cat "$inner_test")"
        rlAssertGrep "TMT_REBOOT_COUNT=0" "$inner_test"
        rlAssertGrep "TMT_TEST_RESTART_COUNT=1" "$inner_test"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "rm -rf $run" 0 "Remove run directory"
        rlRun "popd"
    rlPhaseEnd
rlJournalEnd
