.. _common-options:

Common Options
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

This section covers options which are supported across multiple
tmt commands such as selecting the verbosity and debug levels.


.. _verbosity:

Verbosity
------------------------------------------------------------------

By default tmt commands output only the essential information, for
example ``tmt test show`` displays only non-empty test keys:

.. code-block:: console

    $ tmt test show /tests/execute/duration

    /tests/execute/duration
                 summary Verify that the test duration is correctly handled
                 contact Petr Šplíchal <psplicha@redhat.com>
                    test ./test.sh
                    path /tests/execute/duration
               framework beakerlib
                  manual false
                     tty false
                 require 'tmt+all' and 'tmt+provision-container'
             environment TMT_FEELING_SAFE: 1
                duration 30m
                 enabled true
                  result respect
       restart_max_count 1
     restart_with_reboot false
                     tag 'provision-container' and 'provision-virtual'
                    tier 3

In order to show additional information such as the list of source
files from which the test metadata are gathered, use ``-v`` or
``--verbose``:

.. code-block:: console

    $ tmt test show -v /tests/execute/duration

    /tests/execute/duration
                 summary Verify that the test duration is correctly handled
                 contact Petr Šplíchal <psplicha@redhat.com>
                       ...
                     tag 'provision-container' and 'provision-virtual'
                    tier 3
                 sources /home/user/teemtee/tmt/tests/main.fmf
                         /home/user/teemtee/tmt/tests/execute/main.fmf
                         /home/user/teemtee/tmt/tests/execute/duration/main.fmf
                  fmf-id url: https://github.com/teemtee/tmt.git
                         ref: psss-docs-verbosity
                         name: /tests/execute/duration
                     web https://github.com/teemtee/tmt/tree/psss-docs-verbosity/tests/execute/duration/main.fmf

Some commands provide more verbosity levels. For example the ``tmt
run`` command provides three verbosity levels in addition to the
default output so that users can pick the right amount of detail
about the test execution progress. Let's have a look at how the
``execute`` step looks under different verbosity levels:

By default only the name of the currently executed test is shown:

.. code-block:: console

    $ tmt run

    execute
        execute task #1: discover-greetings on provision-fedora
        how: tmt
        progress: /test/hi [1/2]
        summary: 2 tests executed

With level 1 verbosity each test is listed with the result and
execution time. Note that the indentation is not tied with the
respective verbosity level.

.. code-block:: console

    $ tmt run -v

    execute
        execute task #1: discover-greetings on provision-fedora
        how: tmt
        ignore-duration: false
        exit-first: false
            00:00:00 pass /test/hi (on provision-fedora) [1/2]
            00:00:00 fail /test/bye (on provision-fedora) [2/2]
        summary: 2 tests executed

On level 2 the test summary, executed commands and duration
deadlines are shown as well:

.. code-block:: console

    $ tmt run -vv

    execute
        execute task #1: discover-greetings on provision-fedora
        how: tmt
        ignore-duration: false
        exit-first: false
            test: Say hi
                duration deadline: 300 seconds, at 10:01:37 2026-12-14 UTC
                cmd: echo hi
                00:00:00 pass /test/hi (on provision-fedora) [1/2]
            test: Say bye
                duration deadline: 300 seconds, at 10:01:38 2026-12-14 UTC
                cmd: echo bye && exit 1
                00:00:00 fail /test/bye (on provision-fedora) [2/2]
        summary: 2 tests executed

And with the full verbosity, the complete test output is included
as well prefixed with ``stdout`` or ``stderr`` respectively:

.. code-block:: console

    $ tmt run -vvv

    execute
        execute task #1: discover-greetings on provision-fedora
        how: tmt
        order: 50
        ignore-duration: false
        exit-first: false
            test: Say hi
                duration deadline: 300 seconds, at 10:02:01 2026-12-14 UTC
                cmd: echo hi
                stdout: hi
                00:00:00 pass /test/hi (on provision-fedora) [1/2]
            test: Say bye
                duration deadline: 300 seconds, at 10:02:02 2026-12-14 UTC
                cmd: echo bye && exit 1
                stdout: bye
                00:00:00 fail /test/bye (on provision-fedora) [2/2]
        summary: 2 tests executed

In addition to setting the log level for the whole run it is also
possible to raise verbosity for selected steps only. For example,
when interested in detailed progress of the package installation,
raise verbosity of the ``prepare`` step in this way:

.. code-block:: console

    $ tmt run --all prepare -vvv

See :ref:`verbosity-levels` for detailed description of individual
levels.


.. _debugging:

Debugging
------------------------------------------------------------------

The debugging features are primarily intended for tmt developers.
But when something does not work as expected and the culprit is
not obvious from the regular output, it might be useful even for a
regular user to check what is happening under the hood.

In order to enable debugging logs use the ``-d`` or ``--debug``
options, or set the ``TMT_DEBUG`` environment variable to the
desired level. Additional messages related to specific areas can
be enabled using :ref:`log-topics`.

A common way to investigate problems during test execution is to
enable the highest level for both verbosity and debugging:

.. code-block:: console

    $ tmt run -vvv -ddd

See :ref:`debug-levels` for detailed description of individual
levels.


.. _log-topics:

Log Topics
------------------------------------------------------------------

While the verbosity and debug levels control *how much* detail is
shown, log topics allow to select *which area* should be covered
in more detail. Some messages are useful only when investigating
a particular problem, for example how ``adjust`` rules were
evaluated or which changes were made by a policy. Showing them
at any verbosity or debug level would clutter the output for
everyone, so they are assigned a topic and hidden by default.

Log topics are opt-in. A message assigned to a topic is shown only
when both of the following conditions are met:

* the topic is enabled using the ``--log-topic`` option or the
  ``TMT_LOG_TOPIC`` environment variable
* the current verbosity or debug level is high enough for the
  message

Topics cover both :ref:`verbosity` and :ref:`debugging` messages.
Enabling a topic never hides any other output, messages which do
not belong to any topic are shown as usual.

For example, decisions about ``adjust`` rules are verbose messages
of level 3. In order to see them, enable the topic and raise the
verbosity as well:

.. code-block:: console

    $ tmt -vvv --log-topic adjust-decisions -c distro=fedora test show

    Adjust rule applied to '/test':
        when: distro == fedora
        enabled: false
    Adjust rule skipped on '/test':
        when: arch == s390x
        tier: 2
    Adjust rule not applied to '/test':
        when: distro == rhel
        tier: 1
    /test
                 summary Basic sanity
                    test ./test.sh
                         ...

Policy changes are logged on the default level, so enabling the
topic is enough to see how a policy modified the metadata:

.. code-block:: console

    $ tmt --log-topic policy test export --policy-file policy.yaml .

    Apply tmt policy 'policy.yaml' to tests.
        Modified '/test':
            - environment: {}

            + environment:
            +   FOO: bar

            Field value source changed from default to policy

Multiple topics can be enabled by repeating the option, or by
providing a space-separated list in the environment variable:

.. code-block:: console

    $ tmt run --log-topic adjust-decisions --log-topic policy ...
    $ TMT_LOG_TOPIC="adjust-decisions policy" tmt run ...

See the :py:class:`tmt.log.Topic` class for the list of available
topics. The list is expected to grow. The intent is to keep the
verbosity and debug levels concise by moving large or specialized
output, such as the complete environment passed to each executed
command, or the output of commands which are not tests, under
dedicated topics which can be enabled on demand.


.. _dry-mode:

Dry Mode
------------------------------------------------------------------

In dry mode, tmt reads and validates metadata, resolves
configurations, and reports what it would do, but skips every
action that modifies state: no guests are provisioned, no guest
commands are executed, no results are submitted. It is a safe way
to see which steps and phases would run without triggering any
side effects.

Use the ``-n`` or ``--dry`` options to enable dry mode:

.. code-block:: console

    $ tmt run --dry

**What dry mode allows:**

* Reading, parsing, and validating metadata
* Creating and modifying the local :term:`run workdir`
* Showing which steps, phases, and plugins would be executed
* Read-only network queries during ``tmt tests import`` and
  ``tmt tests export`` for nitrate and polarion, to produce
  meaningful dry-run output

**What dry mode skips:**

* Creating or modifying resources (guests, containers, images)
* Network access (git clones, fetching remote images or sources,
  importing remote plans)
* Executing any commands on guests
* Submitting results or tasks to external services (nitrate,
  polarion, reportportal, etc.)
* Removing provisioned guests, run workdirs, or images

The following sections describe the behavior of each step in
dry mode:

discover
    No tests are discovered. No remote data is fetched.
    The step reports which discover phases would run.

provision
    No images are pulled or built. No guests are provisioned.
    No connections to remote providers are made. The step
    reports which provision phases would run.

prepare
    No commands are executed and no packages are installed
    on guests. The step reports which prepare phases would run.

execute
    Tests are not executed. The step reports the execution
    method and returns empty results.

report
    No external services are used. No local files are created.
    The step reports which report phases would run.

finish
    No finishing tasks are executed on guests. The step reports
    which finish phases would run.

cleanup
    Provisioned guests are not removed. The step reports which
    cleanup phases would run.

login
    Login to the guest is skipped.

Several other commands also support ``--dry``:

``tmt tests create``, ``tmt plans create``, ``tmt stories create``
    No directories or metadata files are written. No links to
    external issue trackers are created.

``tmt tests id``, ``tmt plans id``, ``tmt stories id``
    New UUIDs are generated and displayed but not written to disk.
    Nodes that already have an id show their existing value.

``tmt tests import``
    Metadata is read and converted but not written to any ``.fmf``
    files.

``tmt tests export``
    Prints the exported item when the output targets local stdout
    (``yaml``, ``json``, ``rst``, etc.), or prints the request
    that would be sent when the output targets an external
    service (``nitrate``, ``polarion``).

``tmt clean``, ``tmt clean runs``, ``tmt clean guests``, ``tmt clean images``
    No workdirs, guests or images are removed. The commands report
    what would be cleaned instead.

``tmt try``
    The interactive session starts but all steps behave as in dry
    mode: no guests are provisioned, no commands are executed on
    guests, and no tests are run.
