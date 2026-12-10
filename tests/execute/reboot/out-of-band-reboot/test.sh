#!/bin/bash
. /usr/share/beakerlib/beakerlib.sh || exit 1

rlJournalStart
    rlPhaseStartSetup
        rlRun "set -o pipefail"
    rlPhaseEnd

    rlPhaseStartTest "Check reboot variables"
        for variable in TMT_REBOOT_COUNT RSTRNT_REBOOTCOUNT REBOOTCOUNT TMT_TEST_RESTART_COUNT; do
            rlLog "$variable=${!variable}"
            rlRun "[[ -n '${!variable}' ]]" 0 \
                "Reboot and restart count variable '$variable' must be defined."
        done
    rlPhaseEnd

    rlPhaseStartTest "Reboot the guest outside of tmt"
        if [ "$TMT_TEST_RESTART_COUNT" == "0" ]; then
            # Stop sshd before rebooting so reconnect waits while the guest is down.
            rlRun "systemctl stop sshd"
            rlRun "systemctl reboot"
            sleep 120
            rlFail "The guest did not reboot"
            exit 1
        fi

        rlLog "The guest rebooted externally and the test was restarted."
    rlPhaseEnd
rlJournalEnd
