.. _guide:

======================
    Guide
======================

This guide will show you the way through the dense forest of
available ``tmt`` features, commands and options. But don't be
afraid, we will start slowly, with the simple examples first. And
then, when your eyes get accustomed to the shadow of omni-present
metadata `trees`__, we will slowly dive deeper and deeper so that
you don't miss any essential functionality which could make your
life smarter, brighter and more joyful. Let's go, follow me...

__ https://fmf.readthedocs.io/en/stable/concept.html#trees


The First Steps
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Installing the main package with the core functionality is quite
straightforward. No worry, the :tmt:story:`/stories/install/minimal`
package has just a few dependencies:

.. code-block:: shell

    sudo dnf install -y tmt

Enabling a simple smoke test in the continuous integration should
be a joy. Just a couple of concise commands, assuming you are in
your project git repository:

.. code-block:: shell

    tmt init --template mini
    vim plans/example.fmf

Open the example plan in your favorite editor and adjust the smoke
test script as needed. Your very first plan can look like this:

.. code-block:: yaml

    summary: Basic smoke test
    execute:
        script: foo --version

Now you're ready to create a new pull request to check out how
it's working. During push, remote usually shows a direct link to
the page with a *Create* button, so now it's only two clicks
away:

.. code-block:: shell

    git add .
    git checkout -b smoke-test
    git commit -m "Enable a simple smoke test"
    git push origin -u smoke-test

But perhaps, you are a little bit impatient and would like to see
the results faster. Sure, let's try the smoke test here and now,
directly on your localhost:

.. code-block:: shell

    tmt --allow-unsafe-behavior=provision/local run --all provision --how local

Note that the extra ``--allow-unsafe-behavior`` option is needed for the
:ref:`/plugins/provision/local` provision plugin as it can be
dangerous to execute unknown code directly on your system. If
you're afraid that the test could break your machine or just want
to keep your environment clean, run it in a container instead:

.. code-block:: shell

    sudo dnf install -y tmt+provision-container
    tmt run -a provision -h container

Or even in a full virtual machine if the container environment is
not enough. We'll use the :ref:`libvirt<libvirt>` to start a new
virtual machine on your localhost. Be ready for a bit more
dependencies here:

.. code-block:: shell

    sudo dnf install -y tmt+provision-virtual
    tmt run -a provision -h virtual

Don't care about the disk space? Simply install ``tmt+all`` and
you'll get :tmt:story:`/stories/install/all` available functionality at
hand. Check the help to list all supported provision methods:

.. code-block:: shell

    sudo dnf install tmt+all
    tmt run provision --help

Now when you've met your ``--help`` friend you know everything you
need to get around without getting lost in the forest of available
options:

.. code-block:: shell

    tmt --help
    tmt run --help
    tmt run provision --help
    tmt run provision --how container --help

Go on and explore. Don't be shy and ask, ``--help`` is eager to
answer all your questions ;-)


Under The Hood
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Now let's have a brief look under the hood. For storing all config
data we're using the `Flexible Metadata Format`__. In short, it is
a ``yaml`` format extended with a couple of nice features like
:ref:`inheritance` or :ref:`elasticity` which help to maintain
even large data efficiently without unnecessary duplication.

.. _tree:

Trees
------------------------------------------------------------------

The data are organized into `trees`__. Similarly as with ``git``,
there is a special ``.fmf`` directory which marks the root of the
fmf metadata tree. Use the ``init`` command to initialize it:

.. code-block:: shell

    tmt init

Do not forget to include this special ``.fmf`` directory in your
commits, it is essential for building the fmf tree structure which
is created from all ``*.fmf`` files discovered under the fmf root.

__ https://fmf.readthedocs.io
__ https://fmf.readthedocs.io/en/stable/concept.html#trees


Plans
------------------------------------------------------------------

As we've seen above, in order to enable testing the following plan
is just enough:

.. code-block:: yaml

    execute:
        script: foo --version

Store these two lines in a ``*.fmf`` file and that's it. Name and
location of the file is completely up to you, plans are recognized
by the ``execute`` key which is required. Once the newly created
plan is submitted to the CI system test script will be executed.

By the way, there are several basic templates available which can
be applied already during the ``init`` by using the ``--template``
option or the short version ``-t``. The minimal template, which
includes just a simple plan skeleton, is the fastest way to get
started:

.. code-block:: shell

    tmt init -t mini

:tmt:story:`/spec/plans` are used to enable testing and group relevant
tests together. They describe how to :tmt:story:`/spec/plans/discover`
tests for execution, how to :tmt:story:`/spec/plans/provision` the
environment, how to :tmt:story:`/spec/plans/prepare` it for testing, how
to :tmt:story:`/spec/plans/execute` tests, :tmt:story:`/spec/plans/report`
results and finally how to :tmt:story:`/spec/plans/finish` the test job.

Here's an example of a slightly more complex plan which changes
the default provision method to container to speed up the testing
process and ensures that an additional package is installed before
the testing starts:

.. code-block:: yaml

    provision:
        how: container
        image: fedora:33
    prepare:
        how: install
        package: wget
    execute:
        how: tmt
        script: wget http://example.org/

Note that each of the steps above uses the ``how`` keyword to
choose the desired method which should be applied. Steps can
provide multiple implementations which enables you to choose the
best one for your use case. For example to prepare the guest it's
possible to use the :ref:`/plugins/prepare/install` method for
simple package installations, :ref:`/plugins/prepare/ansible`
for more complex system setup or :ref:`/plugins/prepare/shell`
for arbitrary shell commands.


Tests
------------------------------------------------------------------

Very often testing is much more complex than running just a
single shell script. There might be many scenarios covered by
individual scripts. For these cases the ``discover`` step can
be instructed to explore available tests from fmf metadata as
well. The plan will look like this:

.. code-block:: yaml

    discover:
        how: fmf
    execute:
        how: tmt

:tmt:story:`/spec/tests`, identified by the required key ``test``,
define attributes which are closely related to individual test
cases such as the :tmt:story:`/spec/tests/test` script,
:tmt:story:`/spec/tests/framework`, directory :tmt:story:`/spec/tests/path`
where the test should be executed, maximum test
:tmt:story:`/spec/tests/duration` or packages
:tmt:story:`required</spec/tests/require>` to run the test. Here's an
example of test metadata:

.. code-block:: yaml

    summary: Fetch an example web page
    test: wget http://example.org/
    require: wget
    duration: 1m

Instead of writing the plan and test metadata manually, you might
want to simply apply the ``base`` template which contains the plan
mentioned above together with a test example including both test
metadata and test script skeleton for inspiration:

.. code-block:: shell

    tmt init --template base

Similar to plans, it is possible to choose an arbitrary name for
the test. Just make sure the ``test`` key is defined. However, to
organize the metadata efficiently it is recommended to keep tests
and plans under separate folders, e.g. ``tests`` and ``plans``.
This will also allow you to use :ref:`inheritance` to prevent
unnecessary data duplication.


.. _story-metadata:

Stories
------------------------------------------------------------------

It's always good to start with a "why". Or, even better, with a
story which can describe more context behind the motivation.
:tmt:story:`/spec/stories` can be used to track implementation, test and
documentation coverage for individual features or requirements.
Thanks to this you can track everything in one place, including
the project implementation progress. Stories are identified by the
``story`` attribute which every story has to define or inherit.

An example story can look like this:

.. code-block:: yaml

    story:
        As a user I want to see more detailed information for
        particular command.
    example:
      - tmt tests show -v
      - tmt tests show -vvv
      - tmt tests show --verbose

In order to start experimenting with the complete set of examples
covering all metadata levels, use the ``full`` template which
creates a test, a plan and a story:

.. code-block:: shell

    tmt init -t full


Core
------------------------------------------------------------------

Finally, there are certain metadata keys which can be used across
all levels. :tmt:story:`/spec/core` attributes cover general metadata
such as :tmt:story:`/spec/core/summary` or :tmt:story:`/spec/core/description`
for describing the content, the :tmt:story:`/spec/core/enabled`
attribute for disabling and enabling tests, plans and stories and
the :tmt:story:`/spec/core/link` key which can be used for tracking
relations between objects.

Here's how the story above could be extended with the core
attributes ``description`` and ``link``:

.. code-block:: yaml

    description:
        Different verbose levels can be enabled by using the
        option several times.
    link:
      - implemented-by: /tmt/cli.py
      - documented-by: /tmt/cli.py
      - verified-by: /tests/core/dry

Last but not least, the core attribute :tmt:story:`/spec/core/adjust`
provides a flexible way to adjust metadata based on the
:tmt:story:`/spec/context`. But this is rather a large topic, so let's
keep it for another time.


.. _organize-data:

Organize Data
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

In the previous chapter we've learned what :tmt:story:`/spec/tests`,
:tmt:story:`/spec/plans` and :tmt:story:`/spec/stories` are used for. Now the
time has come to learn how to efficiently organize them in your
repository. First we'll describe how to easily :ref:`create` new
tests, plans and stories, how to use :ref:`lint` to verify that
all metadata have correct syntax. Finally, we'll dive into
:ref:`inheritance` and :ref:`elasticity` which can substantially
help you to minimize data duplication.

.. _create:

Create
------------------------------------------------------------------

When working on the test coverage, one of the most common actions
is creating new tests. Use ``tmt test create`` to simply create a
new test based on a template:

.. code-block:: shell

    $ tmt test create /tests/smoke
    Template (shell or beakerlib): shell
    Directory '/home/psss/git/tmt/tests/smoke' created.
    Test metadata '/home/psss/git/tmt/tests/smoke/main.fmf' created.
    Test script '/home/psss/git/tmt/tests/smoke/test.sh' created.

As for now there are two test `templates`__ available, ``shell``
for simple scripts written in shell and ``beakerlib`` with a basic
skeleton demonstrating essential functions of this shell-level
testing framework. If you want to be faster, specify the desired
template directly on the command line using ``--template`` or
``-t``:

__ https://github.com/teemtee/tmt/tree/main/tmt/templates

.. code-block:: shell

    $ tmt test create --template shell /tests/smoke
    $ tmt test create -t beakerlib /tests/smoke

To create multiple tests at once, you can specify multiple names
at the same time:

.. code-block:: shell

    $ tmt tests create -t shell /tests/core /tests/base /tests/full

If you'd like to link relevant issues when creating a test, specify
the links via ``[RELATION:]TARGET`` on the command line using
``--link``:

.. code-block:: shell

    $ tmt test create /tests/smoke --link foo
    $ tmt test create /tests/smoke --link foo --link verifies:https://foo.com/a/b/c

In a similar way, the ``tmt plan create`` command can be used to
create a new plan with templates:

.. code-block:: shell

    tmt plan create --template mini /plans/smoke
    tmt plan create -t full /plans/features

When creating many plans, for example when migrating the whole
test coverage from a different tooling, it might be handy to
override default template content directly from the command line.
For this use individual step options such as ``--discover`` and
provide desired data in the ``yaml`` format:

.. code-block:: shell

    tmt plan create /plans/custom --template mini \
        --discover '{how: "fmf", name: "internal", url: "https://internal/repo"}' \
        --discover '{how: "fmf", name: "external", url: "https://external/repo"}'

Now it will be no surprise for you that for creating a new story
the ``tmt story create`` command can be used with the very same
possibility to choose the right template:

.. code-block:: shell

    tmt story create --template full /stories/usability

Sometimes you forget something, or just things may go wrong and
you need another try. In such case add ``-f`` or ``--force`` to
quickly overwrite existing files with the right content.


.. _custom_templates:

Custom Templates
------------------------------------------------------------------

If you create new tests often, you might want to create a custom
template in order to get quickly started with a new test skeleton
tailored exactly to your needs. The same applies for plans and
stories.

Templates can be defined inside the config directory
``TMT_CONFIG_DIR`` under the ``templates`` subdirectory. If the
config directory is not explicitly set, the default config
directory ``~/.config/tmt/templates`` is used. Use the following
directory structure when creating custom templates:

* ``~/.config/tmt/templates/story`` for story metadata
* ``~/.config/tmt/templates/plan`` for plan metadata
* ``~/.config/tmt/templates/test`` for test metadata
* ``~/.config/tmt/templates/script`` for test scripts

We use Jinja for templates, so your template files must have the
``.j2`` file extension. You can also apply default Jinja filters
to your templates.

To use your custom templates, use the ``--template`` option with
your template name. For example, if you have created a
``feature.j2`` story template:

.. code-block:: shell

    tmt stories create --template feature /stories/download
    tmt stories create -t feature /stories/upload

In the very same way you can create your custom templates for new
plans and tests. Tests are a bit special as they also need a
script template in addition to the test metadata. By default, both
test metadata and test script use the same template name, so for a
``web`` template the command line would look like this:

.. code-block:: shell

    tmt tests create --template web /tests/server
    tmt tests create -t web /tests/client

If you want to use a different template for the test script, use
the ``--script`` option. For example, it might be useful to have
a separate ``multihost.j2`` template for complex scenarios where
multiple guests are involved:

.. code-block:: shell

    tmt tests create --template web --script multihost /tests/download
    tmt tests create -t web -s multihost /tests/upload

Sometimes it might be useful to maintain common templates on a
single place and share them across the team. To use a remote
template just provide the URL to the ``--template`` option. If you
want to use a custom remote template for tests, you need to use
both ``--template`` and ``--script`` options. For example:

.. code-block:: shell

    tmt tests create \
        --template https://team.repo/web.j2 \
        --script https://team.repo/multihost.j2 \
        /tests/download

.. versionadded:: 1.30


.. _lint:

Lint
------------------------------------------------------------------

It is easy to introduce a syntax error to one of the fmf files and
make the whole tree broken. The ``tmt lint`` command performs a
set of :ref:`lint-checks` which compare the stored metadata
against the specification and reports anything suspicious:

.. code-block:: shell

    $ tmt lint /tests/execute/basic
    /tests/execute/basic
    pass C000 fmf node passes schema validation
    warn C001 summary should not exceed 50 characters
    pass T001 correct keys are used
    pass T002 test script is defined
    pass T003 directory path is absolute
    pass T004 test path '/home/psss/git/tmt/tests/execute/basic' does exist
    skip T005 legacy relevancy not detected
    skip T006 legacy 'coverage' field not detected
    skip T007 not a manual test
    skip T008 not a manual test
    pass T009 all requirements have type field

There is a broad variety of options to control what checks are
applied on tests, plans and stories:

.. code-block:: shell

    # Lint everything, everywhere
    tmt lint

    # Lint just selected plans
    tmt lint /plans/features
    tmt plans lint /plans/features

    # Change the set of checks applied - enable some, disable others
    tmt lint --enable-check T001 --disable-check C002

See the :ref:`lint-checks` page for the list of available checks
or use the ``--list-checks`` option. For the full list of options,
see ``tmt lint --help``.

.. code-block:: shell

    # All checks tmt has for tests, plans and stories
    tmt lint --list-checks

    # All checks tmt has for tests
    tmt tests lint --list-checks

You should run ``tmt lint`` before pushing changes, ideally even
before you commit your changes. You can set up `pre-commit`__ to
do it for you. Add to your repository's ``.pre-commit-config.yaml``:

.. code-block:: yaml

    repos:
    - repo: https://github.com/teemtee/tmt.git
      rev: 1.29.0
      hooks:
      - id: tmt-lint

This will run ``tmt lint --source`` for all modified fmf files.
There are hooks to just check tests ``tmt-tests-lint``, plans
``tmt-plans-lint`` or stories ``tmt-stories-lint`` explicitly.
From time to time you might want to run ``pre-commit autoupdate``
to refresh config to the latest version.

__ https://pre-commit.com/#install

.. _inheritance:

Inheritance
------------------------------------------------------------------

The ``fmf`` format provides a nice flexibility regarding the file
location. Tests, plans and stories can be placed arbitrarily in
the repo. You can pick the location which best fits your project.
However, it makes sense to group similar or closely related
objects together. A thoughtful structure will not only make it
easier to find things and more quickly understand the content, it
also allows to prevent duplication of common metadata which would
be otherwise repeated many times.

Let's have a look at some tangible example. We create separate
directories for tests and plans. Under each of them there is an
additional level to group related tests or plans together:

.. code-block::

    ├── plans
    │   ├── features
    │   ├── install
    │   ├── integration
    │   ├── provision
    │   ├── remote
    │   └── sanity
    └── tests
       ├── core
       ├── full
       ├── init
       ├── lint
       ├── login
       ├── run
       ├── steps
       └── unit

Vast majority of the tests is executed using a ``./test.sh``
script which is written in ``beakerlib`` framework and almost all
tests require ``tmt`` package to be installed on the system. So
the following test metadata are common:

.. code-block:: yaml

    test: ./test.sh
    framework: beakerlib
    require: [tmt]

Instead of repeating this information again and again for each test
we place a ``main.fmf`` file at the top of the ``tests`` tree:

.. code-block::

    tests
    ├── main.fmf
    ├── core
    ├── full
    ├── init
    ...

.. _virtual-tests:

Virtual Tests
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

Sometimes it might be useful to reuse test code by providing
different parameter or an environment variable to the same test
script. In such cases inheritance allows to easily share the
common setup:

.. code-block:: yaml

    test: ./test.sh
    require: curl

    /fast:
        summary: Quick smoke test
        tier: 1
        duration: 1m
        environment:
            MODE: fast

    /full:
        summary: Full test set
        tier: 2
        duration: 10m
        environment:
            MODE: full

In the example above, two tests are defined, both executing the
same ``test.sh`` script but providing a different environment
variable which instructs the test to perform a different set of
actions.

.. _inherit-plans:

Inherit Plans
^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^

If several plans share similar content it is possible to use
inheritance to prevent unnecessary duplication of the data:

.. code-block:: yaml

    discover:
        how: fmf
        url: https://github.com/teemtee/tmt
    prepare:
        how: ansible
        playbook: ansible/packages.yml
    execute:
        how: tmt

    /basic:
        summary: Quick set of basic functionality tests
        discover+:
            filter: tier:1

    /features:
        summary: Detailed tests for individual features
        discover+:
            filter: tier:2

Note that a ``+`` sign should be used if you want to extend the
parent data instead of replacing them. See the `fmf features`_
documentation for a detailed description of the hierarchy,
inheritance and merging attributes.

.. _fmf features: https://fmf.readthedocs.io/en/latest/features.html

.. _elasticity:

Elasticity
------------------------------------------------------------------

Depending on the size of your project you can choose to store all
configuration in just a single file or rather use multiple files
to store each test, plan or story separately. For example, you can
combine both the plan and tests like this:

.. code-block:: yaml

    /plan:
        summary:
            Verify that plugins are working
        discover:
            how: fmf
        provision:
            how: container
        prepare:
            how: install
            package: did
        execute:
            how: tmt

    /tests:
        /bugzilla:
            test: did --bugzilla
        /github:
            test: did --github
        /koji:
            test: did --koji

Or you can put the plan in one file and tests into another one:

.. code-block:: yaml

    # plan.fmf
    summary:
        Verify that plugins are working
    discover:
        how: fmf
    provision:
        how: container
    prepare:
        how: install
        package: did
    execute:
        how: tmt

    # tests.fmf
    /bugzilla:
        test: did --bugzilla
    /github:
        test: did --github
    /koji:
        test: did --koji

Or even each test can be defined in a separate file:

.. code-block:: yaml

    # tests/bugzilla.fmf
    test: did --bugzilla

    # tests/github.fmf
    test: did --github

    # tests/koji.fmf
    test: did --koji

You can start with a single file when the project is still small.
When some branch of the config grows too much, you can easily
extract the large content into a new separate file.

The :ref:`tree` built from the scattered files stay identical if
the same name is used for the file or directory containing the
data. For example, the ``/tests/koji`` test from the top
``main.fmf`` config could be moved to any of the following
locations without any change to the resulting `fmf` tree:

.. code-block:: yaml

    # tests.fmf
    /koji:
        test: did --koji

    # tests/main.fmf
    /koji:
        test: did --koji

    # tests/koji.fmf
    test: did --koji

    # tests/koji/main.fmf
    test: did --koji

This gives you a nice flexibility to extend the metadata when and
where needed as your project organically grows.


.. _import-tests:

Import Tests
------------------------------------------------------------------

Use ``tmt tests import`` to gather old metadata stored in
different sources and convert them into the new ``fmf`` format.
By default ``Makefile`` and ``PURPOSE`` files in the current
directory are inspected plus the ``Nitrate`` and ``Polarion`` test
case management systems are contacted to gather all related
metadata.

In order to fetch data from Nitrate you need to have ``nitrate``
module installed. For each test case found in Nitrate separate fmf
file is created with metadata unique to that case. Common metadata
found in all test cases are stored in ``main.fmf``. You can use
``--no-nitrate`` to disable Nitrate integration, ``--no-makefile``
and ``--no-purpose`` switches to disable the other two metadata
sources.

To read data from Polarion you need to install and setup
``pylero`` library (described in `Export Tests`_) and enable it
with the ``--polarion`` flag. You can specify ``--polarion-case-id``
instead of searching by values pulled from other sources and you can specify
``--no-link-polarion`` to not save Polarion links. It reads
summary, description, enabled status, assignee, id, component,
tags and links. If ``id`` is not found in Polarion it's generated
and exported.

Argument ``--polarion-case-id`` can be provided multiple times to import
multiple test cases and it supports setting of test names (separated by ``:``),
if test name is not provided ``Polarion WorkItem ID`` is used
and lastly when ``--no-link-polarion`` is used ``summary`` is taken as test name.
Examples how to use the import with multiple cases and test names:

.. code-block:: shell

    $ tmt test import --polarion --polarion-case-id TMT-123:smoke_test .
    ...
    Metadata successfully stored into '/path/to/test/smoke_test.fmf'.

    $ tmt test import --polarion --polarion-case-id TMT-123:smoke_test --polarion-case-id TMT-124:base_test .
    ...
    Metadata successfully stored into '/path/to/test/main.fmf'.
    Metadata successfully stored into '/path/to/test/smoke_test.fmf'.
    Metadata successfully stored into '/path/to/test/base_test.fmf'.

    $ tmt test import --polarion --polarion-case-id TMT-123 --polarion-case-id TMT-124 .
    ...
    Metadata successfully stored into '/path/to/test/main.fmf'.
    Metadata successfully stored into '/path/to/test/TMT-123.fmf'.
    Metadata successfully stored into '/path/to/test/TMT-124.fmf'.

Manual test cases can be imported from Nitrate using the
``--manual`` option. Provide either ``--case ID`` or ``--plan ID``
with the Nitrate test case/plan identifier to select which test
case should be imported or which test plan should be checked for
manual test cases. Directory ``Manual`` will be created in the fmf
root directory and manual test cases will be imported there.

Example output of metadata conversion:

.. code-block:: shell

    $ tmt test import
    Checking the '/home/psss/git/tmt/examples/convert' directory.
    Makefile found in '/home/psss/git/tmt/examples/convert/Makefile'.
    task: /tmt/smoke
    summary: Simple smoke test
    test: ./runtest.sh
    contact: Petr Splichal <psplicha@redhat.com>
    component: tmt
    duration: 5m
    require: fmf
    recommend: tmt
    Purpose found in '/home/psss/git/tmt/examples/convert/PURPOSE'.
    description:
    Just run 'tmt --help' to make sure the binary is sane.
    This is really that simple. Nothing more here. Really.
    Nitrate test case found 'TC#0603489'.
    extra-summary: tmt convert test
    contact: Petr Šplíchal <psplicha@redhat.com>
    environment:
    {'TEXT': 'Text with spaces', 'X': '1', 'Y': '2', 'Z': '3'}
    tag: ['NoRHEL4', 'NoRHEL5', 'Tier3']
    tier: 3
    component: tmt
    enabled: True
    adjust:
      - enabled: false
        when: distro ~= rhel-4, rhel-5
        continue: false
      - environment:
            PHASES: novalgrind
        when: arch == s390x
        continue: false
    Metadata successfully stored into '/home/psss/git/tmt/examples/convert/main.fmf'.

And here's the resulting ``main.fmf`` file:

.. code-block:: yaml

    summary: Simple smoke test
    description: |
        Just run 'tmt --help' to make sure the binary is sane.
        This is really that simple. Nothing more here. Really.
    contact: Petr Šplíchal <psplicha@redhat.com>
    component:
    - tmt
    test: ./runtest.sh
    require:
    - fmf
    recommend:
    - tmt
    environment:
        TEXT: Text with spaces
        X: '1'
        Y: '2'
        Z: '3'
    duration: 5m
    enabled: true
    tag:
    - NoRHEL4
    - NoRHEL5
    - Tier3
    tier: '3'
    adjust:
      - enabled: false
        when: distro ~= rhel-4, rhel-5
        continue: false
      - environment:
            PHASES: novalgrind
        when: arch == s390x
        continue: false
    extra-summary: tmt convert test
    extra-task: /tmt/smoke
    extra-nitrate: TC#0603489


.. _export-tests:

Export Tests
------------------------------------------------------------------

Use ``tmt tests export`` command to export test metadata into
different formats and tools. By default all available tests are
exported, specify regular expression matching test name to export
only selected tests or use ``.`` to export tests under the current
directory:

.. code-block:: shell

    $ tmt tests export --how nitrate .
    Test case 'TC#0603489' found.
    summary: tmt convert test
    script: /tmt/smoke
    components: tmt
    tags: NoRHEL4 Tier3 NoRHEL5 fmf-export
    default tester: psplicha@redhat.com
    estimated time: 5m
    status: CONFIRMED
    arguments: TEXT='Text with spaces' X=1 Y=2 Z=3
    Structured Field:
    distro = rhel-6: False
    description: Simple smoke test
    purpose-file: Just run 'tmt --help' to make sure the binary is sane.
    This is really that simple. Nothing more here. Really.
    fmf id:
    name: /
    path: /examples/convert
    url: https://github.com/teemtee/tmt.git
    Test case 'TC#0603489' successfully exported to nitrate.

    $ tmt test export --how polarion --project-id TMT --create .
    Test case 'TMT-42' created.
    title: This is case what already exists inside polarion
    description: tmt /existing_testcase - This is case what already exists inside polarion
    script: https://github.com/teemtee/tmt.git
    components: tmt
    tags: integration fmf-export
    enabled: True
    Append the Polarion test case link.
    implements: https://polarion.example/polarion/#/project/TMT/workitem?id=TMT-42
    Test case 'This is case what already exists inside polarion' successfully exported to Polarion.

Before export to ``--how nitrate`` tmt checks that used test
metadata are committed to git and present on ``origin`` remote.
On own risk the failure can be ignored with ``--ignore-git-validation``.

Nitrate test case can be created from test metadata with ``--create``.
By default existing cases are detected each time, if you need to
create additional nitrate test case use ``--duplicate``.
Export will append ``extra-nitrate`` to the test metadata.
Those changes have to be committed and pushed manually.

To include nitrate test case in general plans use ``--general``.
Set of general plans to which the test case will be linked is
detected from the :tmt:story:`/spec/tests/component`. Any additional
general plan will be removed.

For newly created nitrate test case it can be useful to add it
to all open nitrate test runs under its general plans. This can be
done using the ``--link-runs`` option.

Use the ``--bugzilla`` option together with ``--how nitrate`` or
``--how polarion`` to link bugs marked as ``verifies``
in the :tmt:story:`/spec/core/link` attribute with the corresponding
Nitrate/Polarion test case.

Almost all important attributes should be pulled from fmf metadata
both for Nitrate and Polarion including: Title, Description,
Author, Assignee, Automation, Automation script, Level, Component,
Test type, Tags, Importance, Status, Linked BZs and possibly more
in the future.

Also a unique id generated by tmt (automatically during export) is
added into Notes (Nitrate) or tmt ID (Polarion) fields for
matching cases across all test case management systems.

Configuration and guide for setting up nitrate can be found
at https://github.com/psss/python-nitrate

Configuration and guide for setting up pylero can be found
at https://github.com/RedHatQE/pylero


BeakerLib Libraries
------------------------------------------------------------------

In order to prevent unnecessary test code duplication it makes
sense to use a test library which implements frequently repeated
actions. Currently beakerlib libraries are supported. They can be
defined in the :tmt:story:`/spec/tests/require` attribute and are
fetched during the :tmt:story:`/spec/plans/discover` step.

Use the short backward-compatible syntax to fetch libraries from
the `default repository`__:

.. code-block:: yaml

    require: library(openssl/certgen)

__ https://github.com/beakerlib/

The full fmf identifier allows to fetch libraries from arbitrary
location:

.. code-block:: yaml

    require:
      - type: library
        url: https://github.com/beakerlib/openssl
        name: /certgen

See the :tmt:story:`/spec/tests/require` attribute specification for
detailed description of the syntax and available keys.


.. _share-tests:

Share Tests
------------------------------------------------------------------

Tests can be shared across different repositories, significantly
enhancing efficiency, reducing data duplication, and improving
maintainability in the testing workflow.

tmt allows references to external repositories directly within the
``discover`` step of the plan. By specifying the URL of a remote
git repository, tmt can fetch and integrate tests defined within
that repository.

.. code-block:: yaml

    discover:
      # Fetch common tests from a shared repository
      - name: core-tests
        how: fmf
        url: https://github.com/my-org/core-tests.git

      # Discover tests located within this project's own repository
      - name: project-specific
        how: fmf


.. _parametrize-tests:

Parametrize Tests
------------------------------------------------------------------

Often it is desired to run a set of tests with different
configurations, for example with different feature flags enabled
or against different service levels. There are multiple ways to
achieve this in ``tmt``, let's discover some of them.

Below you can find a couple of simple working examples you can
experiment with. Feel free to copy and paste them to your
directory and try out how each of them works.

The first option is to use the concept of :ref:`virtual-tests` and
define the desired environment variable for each test separately.
In this case there is only a single plan. Environment combinations
happen on the test level.

.. code-block:: yaml

    /plan:
        discover:
            how: fmf
        provision:
            how: local
        execute:
            how: tmt

    /test:
        /one:
            test: echo first test on level $LEVEL

            /level-7:
                environment:
                    LEVEL: 7
            /level-8:
                environment:
                    LEVEL: 8

        /two:
            test: echo second test on level $LEVEL
            /level-7:
                environment:
                    LEVEL: 7
            /level-8:
                environment:
                    LEVEL: 8

.. tip::

   In order to prevent repeating the same content and simplify
   maintenance you might want to use :ref:`anchors-aliases` to
   define data only once and use multiple times.

Another option is to define ``environment`` on the plan level.
Below you can find an example with two plans, each defining a
different value of the variable and a simple list of tests:

.. code-block:: yaml

    /plan:
        discover:
            how: fmf
        provision:
            how: local
        execute:
            how: tmt

        /level-7:
            environment:
                LEVEL: 7
        /level-8:
            environment:
                LEVEL: 8

    /test:
        /one:
            test: echo first test on level $LEVEL
        /two:
            test: echo second test on level $LEVEL

It is also possible to define several ``discover`` step phases and
use the ``adjust-tests`` key of the :ref:`/plugins/discover/fmf`
discover plugin to modify metadata of all discovered tests,
including setting the desired environment variables.

.. code-block:: yaml

    /plan:
        discover:
          - how: fmf
            adjust-tests:
                environment+:
                    LEVEL: 7
          - how: fmf
            adjust-tests:
                environment+:
                    LEVEL: 8
        provision:
            how: local
        execute:
            how: tmt

    /test:
        /one:
            test: echo first test on level $LEVEL
        /two:
            test: echo second test on level $LEVEL

Finally, environment variables can come from the command line as
well. When executing the ``tmt run`` command directly you can use
the ``--environment`` option and simply loop through all supported
values:

.. code-block:: shell

   for level in {1..9}; do
       tmt run --environment LEVEL=$level
    done

Every occurrence of ``$LEVEL`` in the test or plan metadata will
be substituted with the corresponding value. For the use case
above the config would look like this:

.. code-block:: yaml

    /plan:
        discover:
            how: fmf
        provision:
            how: local
        execute:
            how: tmt

    /test:
        /one:
            test: echo first test on level $LEVEL
        /two:
            test: echo second test on level $LEVEL

.. _parametrize-plans:

Parametrize Plans
------------------------------------------------------------------

It is possible to parametrize plans using environment variables and
context. This may be useful to reduce duplication, for example in
CI systems.

For :tmt:story:`/spec/plans/environment` variables the syntax is
standard, both ``$var`` and ``${var}`` may be used. The values of
variables are taken from the ``--environment`` command line option
and the ``environment`` plan attribute. If a variable is defined
using both the attribute and the option, the value from the
``--environment`` option has a priority:

.. code-block:: yaml

    discover:
        how: fmf
        url: https://github.com/teemtee/${REPO}

    $ tmt run -e REPO=tmt

Variables can be also utilized to pick tests from specific discovery phase.
The command line (``tmt run tests --name ...``) applies for the whole discovery
step and would select more tests than required in the case the test names are not unique:

.. code-block:: yaml

    discover:
      - how: fmf
        url: https://github.com/teemtee/tmt.git
        test: ${PICK_TMT}
      - how: fmf
        url: https://github.com/teemtee/fmf.git
        test: ${PICK_FMF}

    $ tmt run -e PICK_TMT='^/tests/core/ls$' -e PICK_FMF='^/tests/(unit|basic/ls)$'

For :tmt:story:`context</spec/context>` parametrization the syntax is
``$@dimension`` or ``$@{dimension}``. The values are set according
to the defined context specified using ``--context`` command line
option and the ``context`` plan attribute:

.. code-block:: yaml

    context:
        branch: main
    discover:
        how: fmf
        url: https://github.com/teemtee/tmt
        ref: $@{branch}

    $ tmt -c branch=tmt run


.. _dynamic-ref:

Dynamic ``ref`` Evaluation
------------------------------------------------------------------

When using test branching for test maintenance it becomes handy to
be able to set :ref:`ref</plugins/discover/fmf>` dynamically
depending on the provided :tmt:story:`/spec/context`. This is possible
using a special file in tmt format stored in a default branch of a
tests repository. That special file should contain rules assigning
attribute ``ref`` in an ``adjust`` block depending on the context.

Dynamic ``ref`` assignment is enabled whenever a test plan reference
has the format ``ref: @FILEPATH``.

Example of a test plan:

.. code-block:: yaml

    discover:
        how: fmf
        url: https://github.com/teemtee/repo
        ref: "@.tmtref"

Example of a dynamic ``ref`` definition file in ``repo/.tmtref``:

.. code-block:: yaml

    ref: main
    adjust:
      - when: distro == centos-stream-9
        ref: rhel-9
      - when: distro == fedora
        ref: fedora
      - when: distro == rhel-9
        ref: rhel-9

The definition file can also be parametrized using environment
variables or context dimensions:

.. code-block:: yaml

    ref: main
    adjust:
      - when: distro == fedora or distro == rhel
        ref: $@distro


.. _adjust-metadata:

Adjust Metadata
------------------------------------------------------------------

Sometimes metadata needs to be adjusted based on the context.
For example, the user might want to enable a test only for a
specific architecture or skip a plan when running in a container.
The core attribute :tmt:story:`/spec/core/adjust` provides a flexible
way to achieve this. It allows to modify various attributes of
the tests, plans, or stories depending on the current
:tmt:story:`/spec/context`.

This feature helps with creating adaptable and reusable metadata,
reducing the need for multiple versions of similar configurations.
Rules can be defined to conditionally change attributes
like ``enabled``, ``environment``, ``require`` or even the
test script itself.

.. code-block:: yaml

    # Disable a test for older distros
    enabled: true
    adjust:
        enabled: false
        when: distro < fedora-33
        because: the feature was added in Fedora 33


.. _anchors-aliases:

Anchors and Aliases
------------------------------------------------------------------

When you need to specify the same variable multiple times in a
single file, the ``yaml`` feature called `Anchors and Aliases`__
can come handy. You can define an anchor before an item to save
it for future usage with an `alias`__.

.. code-block:: yaml

    # Example of an anchor:
    discover:
        how: fmf
        test: &stable
          - first
          - second

    # Which you can then use later in the same file as an alias:
    discover:
        how: fmf
        exclude: *stable

__ https://yaml.org/spec/1.2.2/#3222-anchors-and-aliases
__ https://yaml.org/spec/1.2.2/#alias-nodes

.. _git-metadata:

Git Metadata
------------------------------------------------------------------

In order to save space and bandwidth, the ``.git`` directory is
not synced to the guest by default. If you want to have it
available, use the respective ``discover`` step option to have it
copied to the guest.

.. code-block:: yaml

    discover:
      - name: Keep git for fmf discovery
        how: fmf
        sync-repo: true

.. code-block:: yaml

    discover:
      - name: Keep git for shell discovery
        how: shell
        keep-git-metadata: true

.. note::

    Git metadata cannot be copied for the ``prepare`` or
    ``finish`` steps yet.


.. _/plugins/discover/when:
.. _/plugins/finish/when:
.. _/plugins/prepare/when:
.. _/plugins/report/when:
.. _when-config:

Conditional step configuration
------------------------------

.. versionadded:: 1.40

Sometimes, the plan is expected to cover a broad set of environments;
however, some step configurations may not be applicable everywhere.
While :tmt:story:`/spec/core/adjust` can be used to construct the plan
in this way, it soon becomes difficult to read.

Using the ``when`` key makes it easier to restrict a step configuration
to run only if any of the specified rules matches.
The syntax is the same as in ``adjust`` and :tmt:story:`/spec/context`.
Its value can be either a single rule or a list of rules.

.. code-block:: yaml

    prepare:
      - name: Prepare config to run only on Fedora
        when: distro == fedora
        how: shell
        script: ./fedora_specific.sh
      - name: Runs always
        how: shell
        script: ./setup.sh
      - name: More rules in 'when' key
        how: shell
        script: ./something.sh
        when:
        - arch != x86_64
        - initiator == human && distro == fedora



.. include:: guide/execute-tests.inc.rst



.. _track-coverage:

Track Coverage
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Writing tests and plans is just one part of the job. It is
equally important to know what is already covered and what
still needs attention. In this chapter we will
:ref:`explore-stories` to see what has been proposed, check the
:ref:`story-coverage` to find the remaining gaps and
:ref:`link-issues` with the tests and plans which verify them.


.. _explore-stories:

Explore Stories
------------------------------------------------------------------

The stories introduced in the :ref:`story-metadata` section are
not just a piece of documentation. Once your project collects a
couple of them, tmt can help you to navigate the whole set and
watch how the implementation progresses.

New stories are created just like tests and plans, see
:ref:`create` for the available templates. Use ``tmt story ls``
to list the story names and ``tmt story show`` to inspect the
details:

.. code-block:: shell

    tmt story ls
    tmt story show

Both commands accept a regular expression to narrow down the
selection. Use the single dot notation to pick only the stories
under the current working directory:

.. code-block:: shell

    tmt story ls cli
    tmt story show .

Every story can track whether it has been implemented, verified
by tests and documented. This allows you to select stories by the
state they are in, which is handy when looking for the work which
still needs to be done:

.. code-block:: shell

    # Stories not covered by tests yet
    tmt story ls --unverified

    # Stories still waiting for documentation
    tmt story ls --undocumented


.. _story-coverage:

Story Coverage
------------------------------------------------------------------

Filtering tells you which stories are in a given state. To see
the whole picture at once, the ``tmt story coverage`` command
summarizes the implementation, test and documentation status
across all stories, optionally narrowed down by a regular
expression:

.. code-block:: shell

    $ tmt story coverage cli/story
    code test docs story
    done todo done /stories/cli/story/coverage/code
    done todo done /stories/cli/story/coverage/docs
    done todo done /stories/cli/story/coverage/overview
    done todo done /stories/cli/story/coverage/test
    done todo done /stories/cli/story/create
    todo todo todo /stories/cli/story/export/html
    done todo todo /stories/cli/story/export/rst
    done todo done /stories/cli/story/filter
    done done done /stories/cli/story/ls
    done todo done /stories/cli/story/show
     90%  10%  80% from 10 stories

See the :tmt:story:`story command reference </stories/cli/story>`
for the full set of coverage filters and the rest of the available
options.


.. _link-issues:

Link Issues
------------------------------------------------------------------

You can link issues to the test or plan that covers it. This can
be done either directly during creation of a new test or plan, or
later using the ``tmt link`` command:

.. code-block:: shell

    tmt link --link verifies:https://issues.redhat.com/browse/YOUR-ISSUE tests/core/smoke

In order to enable this feature, create a configuration file
``.config/tmt/link.fmf`` and define an ``issue-tracker`` section
there. Once the configuration is present, it enables the linking
on its own, no further action is needed. The section should have
the following format:

.. code-block:: yaml

    issue-tracker:
      - type: jira
        url: https://redhat.atlassian.net
        tmt-web-url: https://tmt.testing-farm.io/
        email: <EMAIL_ADDRESS_USED_FOR_LOGIN>
        token: <YOUR_PERSONAL_JIRA_TOKEN>

The ``type`` key specifies the type of the issue tracking service
you want to link to (so far only Jira is supported). The ``url``
is the URL of said service. The ``tmt-web-url`` is the URL of the
service that presents tmt metadata in a human-readable form. The
``token`` is a personal token that is used to authenticate the
user. How to obtain this token is described `here
<https://support.atlassian.com/atlassian-account/docs/
manage-api-tokens-for-your-atlassian-account/#Create-an-API-token>`_
(please note that this can vary if you use custom Jira instance).

Once the link is attached to the respective Jira, clicking on it
will take you to the tmt web service with test or plan details.
Here's an example `test`__ and `plan`__. It is also possible to
reference both `test and plan`__ in a single link.

__ https://tmt.testing-farm.io/?test-url=https%3A%2F%2Fgithub.com%2Fteemtee%2Ftmt.git&test-name=%2Ftests%2Fcore%2Fescaping&test-ref=main
__ https://tmt.testing-farm.io/?plan-url=https%3A%2F%2Fgithub.com%2Fteemtee%2Ftmt.git&plan-name=%2Fplans%2Ffeatures%2Fcore&plan-ref=main
__ https://tmt.testing-farm.io/?test-url=https%3A%2F%2Fgithub.com%2Fteemtee%2Ftmt.git&test-name=%2Ftests%2Fcore%2Flink&test-ref=main&plan-url=https%3A%2F%2Fgithub.com%2Fteemtee%2Ftmt.git&plan-name=%2Fplans%2Ffeatures%2Fcore&plan-ref=main

.. versionadded:: 1.37


.. _multihost-testing:

Multihost Testing
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

.. versionadded:: 1.24

Support for basic server/client scenarios is now available.

The :tmt:story:`/spec/plans/provision` step can request multiple guests.
Every guest has a unique ``name`` and may also have an optional ``role``.
Unlike names, roles may be shared by multiple guests and may use any
identifier suitable for the plan. The first example requests two guests
and identifies each guest by name:

.. code-block:: yaml

    provision:
      - name: server
        how: virtual
      - name: client
        how: virtual

The second example describes a separate scenario in which roles group
related guests:

.. code-block:: yaml

    provision:
      - name: main-server
        role: primary
      - name: backup-one
        role: replica
      - name: backup-two
        role: replica
      - name: tester-one
        role: client
      - name: tester-two
        role: client

.. note::

    Use multihost testing when the provisioned guests need to
    **communicate with each other**, for example in a server/client
    setup.

    To run the same tests on several environments or architectures,
    keep a single-guest plan and **run it once per environment**.
    Give each run its own :tmt:story:`/spec/context`, for example
    ``tmt --context arch=aarch64 run``, and use :ref:`adjust-metadata`
    to disable or modify tests which do not fit the given environment.
    Testing Farm does this for you: request several architectures and
    it runs the plan on each of them separately, see the `Testing Farm
    FAQ`__.

    __ https://docs.testing-farm.io/Testing%20Farm/0.1/faq.html#multihost-or-multiple-environments

.. _guest-selection:

Guest selection
------------------------------------------------------------------

The ``where`` key selects provisioned guests by their
:ref:`name or role </plugins/provision/common-keys>`. It accepts a
single name or role, or a list of them. When ``where`` is not set,
discovered tests or phase tasks apply to all provisioned guests.

.. _/plugins/discover/where:
.. _guest-selection-tests:

.. rubric:: Assigning tests to guests

For the :tmt:story:`/spec/plans/discover` step, ``where`` assigns
discovered tests to selected guests. The :tmt:story:`/spec/plans/execute`
step then runs those tests on the assigned guests. This makes it possible
to execute different test code on individual guests.

A name in ``where`` selects the individual guest with that name, while a
role selects every guest assigned to that role. In the following examples,
``server`` and ``client`` select guests from the first provisioning example
by name. In the second example, ``client``, ``replica`` and ``primary``
select guests by role.

.. code-block:: yaml

    # Run a different script for each named guest
    discover:
      - how: shell
        where: client
        tests:
          - name: run-the-client-code
            test: client.py
      - how: shell
        where: server
        tests:
          - name: run-the-server-code
            test: server.py

.. code-block:: yaml

    # Filter different sets of tests for each guest or role
    discover:
      - how: fmf
        filter: tag:client-tests
        where: client
      - how: fmf
        filter: tag:server-tests
        where:
          - replica
          - primary

The granularity of the multihost scenario is on the step phase
level. The user may define multiple ``discover``, ``prepare`` and
``finish`` phases, and everything in them will start on given guests
at the same time when the previous phase completes. The practical
effect is, tmt does not manage synchronization on the test level:

.. code-block:: yaml

    discover:
      - name: server-setup
        how: fmf
        test:
          - /tests/A
        where:
          - server

      - name: tests
        how: fmf
        test:
          - /tests/B
          - /tests/C
        where:
          - server
          - client

In this example, first, everything from the ``server-setup`` phase
would run on guests called ``server``, while guests with the name or
role ``client`` would remain idle. When this phase completes, tmt
would move to the next one, and run everything in ``tests`` on
``server`` and ``client`` guests. The phase would be started at the
same time, more or less, but tmt will not even try to synchronize
the execution of each test from this phase. ``/tests/B`` may still
be running on ``server`` when ``/tests/C`` is already completed on
``client``.

.. _/plugins/finish/where:
.. _/plugins/prepare/where:
.. _guest-selection-tasks:

.. rubric:: Selecting guests for tasks

For the :tmt:story:`/spec/plans/prepare` and
:tmt:story:`/spec/plans/finish` steps, ``where`` selects guests on which
the corresponding preparation or finishing task should run. The examples
below use the guest names and roles from the provisioning examples above.

.. code-block:: yaml

    # Start Apache on the server
    prepare:
      - how: shell
        script: systemctl start httpd
        where: server

    # Apply common setup on the primary server and all replicas
    prepare:
      - how: ansible
        playbook: common.yaml
        where: [primary, replica]

    # Stop Apache on the server
    finish:
      - how: shell
        script: systemctl stop httpd
        where: server

tmt exposes information about guests and roles to all three steps in
the form of files tests and scripts can parse or import.
See the :tmt:story:`/spec/plans/guest-topology` for details. Information
from these files can be then used to contact other guests, connect
to their services, synchronization, etc.

tmt fully supports one test being executed multiple times. This is
especially visible in the format of results, see
:tmt:story:`/spec/results`. Every test is assigned a "serial
number", if the same test appears in multiple discover phases, each
instance would be given a different serial number. The serial number
and the guest from which a result comes from are then saved for each
test result.

.. note::

    As a well-mannered project, tmt of course has a battery of tests
    to make sure the multihost support does not break down. The
    `/tests/multihost/complete`__ test may serve as an inspiration
    for your experiments.

__ https://github.com/teemtee/tmt/tree/main/tests/multihost/complete/data

Synchronization Libraries
------------------------------------------------------------------

The test-level synchronization, as described above, is not
implemented, and this is probably not going to change any time
soon. For the test-level synchronization, please use dedicated
libraries, e.g. one of the following:

  * `RHTS support`__ in Beaker ``rhts-sync-block`` and
    ``rhts-sync-set``,
  * `a beakerlib library`__ by Ondrej Moris, utilizes a shared
    storage, two-hosts only,
  * `a rhts-like distributed version`__ by Karel Srot,
  * `a native beakerlib library`__ by Dalibor Pospisil, a
    distributed version of Ondrej Moris's library, supporting any
    number of hosts.
  * `redis server`__ by Jan Scotka, a simple key-value exchange
    solution between machines. The primary purpose is data
    transfer. It is not a library prepared for synchronization,
    but it's possible to use it as well. See the example to learn
    how to set up a redis server and use it.

__ https://github.com/beaker-project/rhts
__ https://github.com/beakerlib/sync/tree/master/sync
__ https://github.com/RedHat-SP-Security/keylime-tests/tree/main/Library/sync
__ https://github.com/beakerlib/ControlFlow/tree/master/sync
__ https://github.com/teemtee/tmt/tree/main/examples/redis


Current Limits
------------------------------------------------------------------

.. note::

    For the most up-to-date list of issues related to multihost,
    our Github can display all issues with the `multihost`__ label.

* interaction between guests provisioned by different plugins. Think
  "a server from ``podman`` plugin vs client from ``virtual``".
  This is not yet supported, see `this issue`__.

__ https://github.com/teemtee/tmt/labels/multihost
__ https://github.com/teemtee/tmt/issues/2047



.. _dry-mode:

Dry Mode
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

Use the ``-n`` / ``--dry`` flag to enable dry mode. In this mode
tmt reads and validates metadata, resolves configurations, and
reports what it would do, but skips every action that modifies
state: no guests are provisioned, no guest commands are executed,
no results are submitted. It is a safe way to see which steps and
phases would run without triggering any side effects.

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


.. include:: guide/test-runner.inc.rst
.. include:: guide/guest-preparation.inc.rst
.. include:: guide/recipes.inc.rst


Status
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The ``status`` command is used to inspect the progress of runs,
plans and steps that have previously been started:

.. code-block:: shell

    $ tmt status
    status     id
    prepare    /var/tmp/tmt/run-002
    done       /var/tmp/tmt/run-001


Verbosity Levels
------------------------------------------------------------------

With no verbosity (the default), the status of whole runs is
displayed as shown above. The last done step is shown as the run
status (or 'done' if all enabled steps are completed). With more
verbosity (-v), the status of plans in runs is shown:

.. code-block:: shell

    $ tmt status -v
    status     id
    prepare    /var/tmp/tmt/run-002  /base
    done       /var/tmp/tmt/run-001  /advanced
    done       /var/tmp/tmt/run-001  /base

With the highest verbosity (-vv), the status of individual steps
for each plan is displayed:

.. code-block:: shell

    $ tmt status -vv
    disc prov prep exec repo fini  id
    done done done todo todo todo  /var/tmp/tmt/run-002  /base
    done done done done todo done  /var/tmp/tmt/run-001  /advanced
    done done done done todo done  /var/tmp/tmt/run-001  /base


Status Filtering
------------------------------------------------------------------

The runs shown in the status are by default taken from
``/var/tmp/tmt``. The directory containing runs can be specified
using an argument to ``tmt status``:

.. code-block:: shell

    $ tmt status /tmp/run
    status     id
    done       /tmp/run/001

Status of one specific run can also be shown using the ``--id``
option:

.. code-block:: shell

    $ tmt status -vv --id run-002
    disc prov prep exec repo fini  id
    done done done todo todo todo  /var/tmp/tmt/run-002  /base

Runs and plans can also be filtered based on their status. Option
``--abandoned`` can be used to list runs/plans which have
provision step completed but finish step not yet done. This is
useful for finding active containers or virtual machines:

.. code-block:: shell

    $ tmt status --abandoned
    status     id
    prepare    /var/tmp/tmt/run-002

To show only completed runs/plans, ``--finished`` can be used:

.. code-block:: shell

    $ tmt status --finished
    status     id
    done       /var/tmp/tmt/run-001

Finally, ``--active`` displays runs/plans in progress (at least
one enabled step has not been finished):

.. code-block:: shell

    $ tmt status --active
    status     id
    prepare    /var/tmp/tmt/run-002


Clean
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

When running tests, a lot of metadata can gather over time taking
a lot of space. It may be useful to clean it every now and then
using the ``clean`` command. Its goal is to stop the running
guests, remove working directories or remove images. Without any
subcommand, all of these actions are done:

.. code-block:: shell

    $ tmt clean
    clean
        guests
        runs
        images
            testcloud

It may be useful to see exactly which runs are affected using
the ``--verbose`` option:

.. code-block:: shell

    $ tmt clean -v
    clean
        guests
            Stopping guests in run '/var/tmp/tmt/run-001' plan '/base'.
        runs
            Removing workdir '/var/tmp/tmt/run-003'.
            Removing workdir '/var/tmp/tmt/run-002'.
            Removing workdir '/var/tmp/tmt/run-001'.
        images
            testcloud
                warn: Directory '/var/tmp/tmt/testcloud/images' does not exist.

However, before cleaning up all available metadata, you may want
to see what would actually happen using ``--dry`` mode:

.. code-block:: shell

    $ tmt clean -v --dry
    clean
        guests
            Would stop guests in run '/var/tmp/tmt/run-001' plan '/advanced'.
            Would stop guests in run '/var/tmp/tmt/run-001' plan '/base'.
        runs
            Would remove workdir '/var/tmp/tmt/run-002'.
            Would remove workdir '/var/tmp/tmt/run-001'.
        images
            testcloud
                warn: Directory '/var/tmp/tmt/testcloud/images' does not exist.

You may also want to clean everything in only one run using
the ``--id`` or ``--last`` options.

.. code-block:: shell

    $ tmt clean -v --last
    clean
    guests
        Stopping guests in run '/var/tmp/tmt/run-001' plan '/plans/testcloud'.
            finish

                guest: stopped
                guest: removed
                summary: 0 tasks completed
    runs
        Removing workdir '/var/tmp/tmt/run-001'.
    images
        testcloud
            warn: Directory '/var/tmp/tmt/testcloud/images' does not exist.

You can also skip cleaning selected resources using the ``--skip``
option.

.. code-block:: shell

    $ tmt clean -v --last --skip images
    clean
    guests
        Stopping guests in run '/var/tmp/tmt/run-001' plan '/plans/testcloud'.
            finish

                guest: stopped
                guest: removed
                summary: 0 tasks completed
    runs
        Removing workdir '/var/tmp/tmt/run-001'.

In some cases, you may want to have a bit more control over the
behaviour which can be achieved using subcommands and their
options. All of the options described above can be used with
individual subcommands too.


Clean guests
------------------------------------------------------------------

The subcommand ``clean guests`` aims to stop all running guests.
By default, runs are taken from ``/var/tmp/tmt``, this can be
changed using ``--workdir-root`` option of the subcommand:

.. code-block:: shell

    $ tmt clean guests -v --workdir-root /tmp/run
    clean
        guests
            Stopping guests in run '/tmp/run/002' plan '/advanced'.
            Stopping guests in run '/tmp/run/002' plan '/base'.

You may also want to clean the guests in only one run using
``--id`` or ``--last`` options. This serves as an alternative
to ``tmt run --last finish``:

.. code-block:: shell

    $ tmt clean guests -v --last
    clean
        guests
            Stopping guests in run '/var/tmp/tmt/run-003' plan '/advanced'.
            Stopping guests in run '/var/tmp/tmt/run-003' plan '/base'.

The type of provision to be cleaned can be changed using
``--how`` option:

.. code-block:: shell

    $ tmt run provision -h container
    /var/tmp/tmt/run-001
    ...

    $ tmt run provision -h virtual
    /var/tmp/tmt/run-002
    ...

    $ tmt clean guests --how container
    clean
        guests
            Stopping guests in run '/var/tmp/tmt/run-001' plan '/advanced'.
            Stopping guests in run '/var/tmp/tmt/run-001' plan '/base'.

    $ tmt clean guests --how virtual
    clean
        guests
            Stopping guests in run '/var/tmp/tmt/run-002' plan '/advanced'.
            Stopping guests in run '/var/tmp/tmt/run-002' plan '/base'.


Clean workdirs
------------------------------------------------------------------

The goal of ``clean runs`` is to remove workdirs of past runs.
Similarly to above, ``/var/tmp/tmt`` is used by default as run
location and this can be changed using ``--workdir-root`` option:

.. code-block:: shell

    $ tmt clean runs --workdir-root /tmp/run
    clean
        runs
            Removing workdir '/tmp/run/001'.

Only one specific run can also be removed using ``--id`` or
``--last`` options, similarly to ``clean guests``:

.. code-block:: shell

    $ tmt clean runs -v -i /var/tmp/tmt/run-001
    clean
        runs
            Removing workdir '/var/tmp/tmt/run-001'.

You may also want to remove only old runs. This can be achieved
using ``--keep`` option which allows you to specify the number
of latest runs to keep:

.. code-block:: shell

    $ for i in $(seq 1 10); do tmt run; done
    ...

    $ tmt clean runs --dry -v --keep 5
    clean
        runs
            Would remove workdir '/var/tmp/tmt/run-005'.
            Would remove workdir '/var/tmp/tmt/run-004'.
            Would remove workdir '/var/tmp/tmt/run-003'.
            Would remove workdir '/var/tmp/tmt/run-002'.
            Would remove workdir '/var/tmp/tmt/run-001'.


Clean images
------------------------------------------------------------------

The subcommand ``clean images`` removes images of all provision
methods that support it. Currently, only testcloud provision
supports this option, the images are removed from
``/var/tmp/tmt/testcloud/images``:

.. code-block:: shell

    $ tmt clean images
    clean
        images
            testcloud
                Removing '/var/tmp/tmt/testcloud/images/Fedora-Cloud-Base-34_Beta-1.3.x86_64.qcow2'.


Coding
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

If you want to perform more advanced processing of the metadata
which is not supported by the command line use Python. To get
quickly started just import the ``tmt`` module and grow a new
``tmt.Tree`` object:

.. code-block:: python

    import tmt

    tree = tmt.Tree.grow()

    for test in tree.tests():
        print(test.name)

Use the ``tmt.utils.Path`` class when specifying paths:

.. code-block:: python

    from tmt.utils import Path

    tree = tmt.Tree.grow(path=Path("/path/to/the/tree"))

Some functions and methods require a ``logger`` instance. Creating
it and enabling more detailed logging to console is simple:

.. code-block:: python

    import tmt.log
    import tmt.utils

    # Create a new logger with the desired debug/verbosity level
    logger = tmt.log.Logger.create(debug=3, verbose=3)

    # Add a console handler to show debugging output on the terminal
    logger.add_console_handler()

    tmt.utils.git.git_clone(
        url="https://github.com/teemtee/tmt/",
        destination="/tmp/something",
        logger=logger)
