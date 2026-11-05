#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "run=\$(mktemp -d)" 0 "Create a run directory"
        rlRun "pushd data"
    rlPhaseEnd

    rlPhaseStartTest "Clean up ready guests"
        rlRun -s "tmt run --id $run/abc --before execute"
        rlRun -s "podman ps"
        rlAssertGrep "tmt-abc" "$rlRun_LOG"

        rlRun -s "tmt run -vvv --last execute"

        rlRun -s "tmt run -vvv --last cleanup"
        rlAssertGrep "container: removed" "$rlRun_LOG"
        rlRun -s "podman ps -a"
        rlAssertNotGrep "tmt-abc" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartTest "Clean up guests that became unavailable"
        rlRun -s "tmt run --id $run/def --before execute"
        rlRun -s "podman ps"
        rlAssertGrep "tmt-def" "$rlRun_LOG"

        # Stop all provisioned containers so no guest is available for execute.
        rlRun "podman ps --filter name=tmt-def --format '{{.Names}}' | xargs -r podman stop"

        # Executing with no alive containers is an execution error (exit code 2).
        rlRun -s "tmt run -vvv --last execute" 2
        rlAssertGrep "No guests available for execution." "$rlRun_LOG"

        rlRun -s "tmt run -vvv --last cleanup"
        rlAssertGrep "container: removed" "$rlRun_LOG"
        rlRun -s "podman ps -a"
        rlAssertNotGrep "tmt-def" "$rlRun_LOG"
    rlPhaseEnd

    rlPhaseStartCleanup
        rlRun "popd"
        rlGetTestState || rlFileSubmit "$run/log.txt"
        rlRun "rm -r $run" 0 "Remove the run directory"
    rlPhaseEnd
rlJournalEnd
