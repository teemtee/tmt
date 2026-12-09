#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1
. ../../images.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "set -o pipefail"
        rlRun "run=\$(mktemp -d)" 0 "Create run directory"
        rlRun "PROVISION_HOW=${PROVISION_HOW:-container}"
        build_container_image "fedora/latest\:latest"
    rlPhaseEnd

    rlPhaseStartTest "Verbosity levels"
        rlRun "pushd data"
        tmt_run="tmt run --id $run --scratch"

        # Level 0: progress and summaries
        rlRun -s "$tmt_run" 1
        rlAssertGrep "prepare task #1: essential-requires on provision-fedora" $rlRun_LOG
        rlAssertGrep "summary: 2 tests selected" $rlRun_LOG
        rlAssertNotGrep "package: 1 package requested" $rlRun_LOG
        rlAssertNotGrep "pass /test/hi" $rlRun_LOG

        # Level 1: phase inputs and outputs
        rlRun -s "$tmt_run -v" 1
        rlAssertGrep "package: 1 package requested" $rlRun_LOG
        rlAssertGrep "pass /test/hi" $rlRun_LOG
        rlAssertGrep "container: removed" $rlRun_LOG
        rlAssertNotGrep "cmd: " $rlRun_LOG
        rlAssertNotGrep "duration deadline" $rlRun_LOG

        # Level 2: investigation details
        rlRun -s "$tmt_run -vv" 1
        rlAssertGrep "cmd: dnf.* install -y  tree" $rlRun_LOG
        rlAssertGrep "duration deadline: 300 seconds" $rlRun_LOG
        rlAssertGrep "kernel: " $rlRun_LOG
        rlAssertNotGrep "stdout: hi" $rlRun_LOG
        rlAssertNotGrep "order: 50" $rlRun_LOG

        # Level 3: full output
        rlRun -s "$tmt_run -vvv" 1
        rlAssertGrep "stdout: hi" $rlRun_LOG
        rlAssertGrep "order: 50" $rlRun_LOG
        rlAssertGrep "content: hi" $rlRun_LOG

        rlRun "popd"
    rlPhaseEnd

    rlPhaseStartTest "Logging topics"
        rlRun -s "tmt -ddd plan show /plans/features/core > /dev/null"
        rlAssertNotGrep "key source" $rlRun_LOG
        rlAssertNotGrep "normalized fields" $rlRun_LOG

        rlRun -s "tmt --log-topic=key-normalization -ddd plan show /plans/features/core > /dev/null"
        rlAssertGrep "key source" $rlRun_LOG
        rlAssertGrep "normalized fields" $rlRun_LOG
    rlPhaseEnd

    rlPhaseStartTest "Timestamps on terminal"
        rlRun -s "tmt             -dd plan show /plans/features/core > /dev/null"
        rlRun "grep -E '^[[:digit:]]{2}:[[:digit:]]{2}:[[:digit:]]{2} ' $rlRun_LOG" 1

        rlRun -s "tmt --show-time -dd plan show /plans/features/core > /dev/null"
        rlRun "grep -E '^[[:digit:]]{2}:[[:digit:]]{2}:[[:digit:]]{2} ' $rlRun_LOG" 0
    rlPhaseEnd

    rlPhaseStartTest "Verify --quiet suppresses all logging"
        rlRun "pushd invalid"

        rlRun -s "tmt test show"
        rlAssertGrep "warn: /tests: - 'non-existent-key' does not match any of the regexes" "$rlRun_LOG"

        rlRun -s "tmt --quiet test show"
        rlAssertNotGrep "warn: /tests: - 'non-existent-key' does not match any of the regexes" "$rlRun_LOG"

        rlRun "popd"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "rm -rf $run" 0 "Remove run directory"
    rlPhaseEnd
rlJournalEnd
