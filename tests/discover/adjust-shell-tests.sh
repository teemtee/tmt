#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "pushd data"
        rlRun "run=\$(mktemp -d)"
    rlPhaseEnd

    rlPhaseStartTest "Adjust rule not triggered keeps the test"
        rlRun -s "tmt run --scratch -i $run discover plans --name /shell/adjust"
        tests_yaml="$(find $run -name tests.yaml)"
        rlAssertExists "$tests_yaml"
        rlRun -s "yq '.[].name' < $tests_yaml"
        rlAssertGrep "/always" "$rlRun_LOG"
        rlAssertGrep "/conditional" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartTest "Adjust rule triggered disables the test"
        rlRun -s "tmt -c trigger=commit run --scratch -i $run discover plans --name /shell/adjust"
        tests_yaml="$(find $run -name tests.yaml)"
        rlAssertExists "$tests_yaml"
        rlRun -s "yq '.[].name' < $tests_yaml"
        rlAssertGrep "/always" "$rlRun_LOG"
        rlAssertNotGrep "/conditional" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "rm -rf $run"
        rlRun "popd"
    rlPhaseEnd
rlJournalEnd
