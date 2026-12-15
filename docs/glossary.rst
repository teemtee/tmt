========
Glossary
========

Here you can find some common terms used throughout the tmt project.

General
-------

.. glossary::

    test framework
        A tool for writing and running the logic of individual test
        cases, providing primitives such as assertions and fixtures,
        for example ``pytest`` or ``beakerlib``. The way the test
        framework results should be interpreted is defined by the
        :tmt:story:`/spec/tests/framework` key. See also the
        :ref:`test_framework` question for detailed explanation.

Logging
-------

.. glossary::

    logger
        An instance of :py:class:`tmt.log.Logger`, tmt's wrapper around
        Python's standard logger. It carries tmt-specific verbosity,
        debugging, output and handler settings for messages emitted by
        application components.

    guest log
        A file collected by a provision plugin about a guest and its
        behaviour while a run is in progress. The files are stored on
        the runner; the available logs and how they are collected depend
        on the guest plugin and its backing infrastructure. See
        :py:class:`tmt.guest.GuestLog`.

    result log
        A file referenced by a result through
        :py:attr:`tmt.result.BaseResult.log`. It may point to the test's
        ``output.txt``, a submitted file, or another file associated
        with the result. Report plugins may display or upload result
        logs.

    report logs
        tmt has no separate report-log object or result field. Report
        plugins may create their own output files, such as HTML or JUnit
        reports, and may display or upload :term:`result log` files. Use
        the specific report artifact or result log name instead.
        The :tmt:story:`/stories/features/report-log` feature lets a test
        submit a file, which is a :term:`result log`.

    failure log
        A ``failures.yaml`` file attached to a result. It stores
        extracted failure messages (or an empty list), separate from
        full test output. It is a :term:`result log`. The
        :py:attr:`tmt.result.BaseResult.failure_logs` property returns
        matching paths for outcomes ``fail``, ``error``, and ``warn``.

Machines
--------

.. glossary::

   guest
      The machine where the tests are being run.

   runner
      The machine that is running the ``tmt`` command.

Identifiers
-----------

.. glossary::

    fmf id
        An identifier used to uniquely define test, plan or story.
        Consists of ``name``, ``url``, ``ref`` and ``path``. See the
        `fmf identifier`_ documentation for detailed description of
        individual keys.

Directories
-----------

.. glossary::

    import tree
        The ``fmf`` tree cloned into the :term:`run workdir` under the
        ``import`` folder from where the remote plan is imported, e.g.
        ``/var/tmp/tmt/run-123/import/plan``. See :ref:`import-tree` for
        details.

    plan workdir
        Directory used for storing temporary files related to particular
        plan, e.g. ``/var/tmp/tmt/run-123/plans/core``.

    run workdir
        Working directory created for each run used for storing various
        temporary files needed during the test discovery and execution,
        e.g. ``/var/tmp/tmt/run-123/``.

    test tree
        Directory ``tests`` containing test code prepared by the
        ``discover`` step, e.g.
        ``/var/tmp/tmt/run-123/plans/core/discover/default-0/tests``.
        See :ref:`test-tree` for details.

    user tree
        The ``fmf`` tree from which the ``tmt`` command was executed,
        e.g. ``/home/user/git/project``. See :ref:`user-tree` for
        details.

    work tree
        Copy of the :term:`user tree` stored under
        ``plan-workdir/tree``. Path to this directory is available in
        the ``TMT_TREE`` environment variable, e.g.
        ``/var/tmp/tmt/run-123/plans/core/tree``. See :ref:`work-tree`
        for details.

Paths
-----

.. glossary::

    anchor path
        The directory against which relative paths are resolved, the fmf
        metadata root by default or the current working directory when no
        fmf tree is detected. See :ref:`anchor-path` for details.

    fmf path
        The ``path`` key of the :term:`fmf id`, pointing to the location
        of the fmf tree inside its git repository, for example
        ``/tests/feature/data``. See :ref:`fmf-path` for details.

    test path
        The :tmt:story:`/spec/tests/path` key of a test, defining the
        directory to enter before the test is executed, for example
        ``/common/scripts``. See :ref:`test-path` for details.


.. _fmf identifier: https://fmf.readthedocs.io/en/stable/concept.html#identifiers
