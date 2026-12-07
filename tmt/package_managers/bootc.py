import dataclasses
import uuid
from collections.abc import Iterator
from typing import Any, Optional

import fmf.utils

import tmt.utils
from tmt.container import PYDANTIC_V1, ConfigDict, MetadataContainer
from tmt.guest import TransferOptions
from tmt.package_managers import (
    Installable,
    Options,
    PackageManager,
    PackageManagerEngine,
    provides_package_manager,
)
from tmt.utils import Command, CommandOutput, Path, ShellScript

LOCALHOST_BOOTC_IMAGE_PREFIX = "localhost/tmt"


class BootcMetadataContainer(MetadataContainer):
    """
    Metadata container for bootc images.
    References the official bootc host v1 JSON schema(https://bootc-dev.github.io/bootc/host-v1.schema.json).
    This is a minimal version only including relevant fields for tmt.
    """

    if PYDANTIC_V1:

        class Config(MetadataContainer.Config):
            # Allow unknown fields to support schema extensions and newer bootc versions
            extra = "allow"
    else:
        model_config = ConfigDict(extra="allow")


class ImageReference(BootcMetadataContainer):
    image: str


class ImageStatus(BootcMetadataContainer):
    image: ImageReference


class BootEntry(BootcMetadataContainer):
    image: Optional[ImageStatus] = None


class HostStatus(BootcMetadataContainer):
    booted: Optional[BootEntry] = None


class BootcHost(BootcMetadataContainer):
    status: Optional[HostStatus] = None


class BootcEngine(PackageManagerEngine):
    containerfile_directives: list[str]

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        """Initialize bootc engine for package management"""
        super().__init__(*args, **kwargs)

        self.containerfile_directives = []

    @property
    def aux_engine(self) -> PackageManagerEngine:
        """Resolve the image builder only when a package operation needs it."""

        return self.guest.bootc_builder.engine

    def open_containerfile_directives(self) -> None:
        """Initialize containerfile directives"""

        if self.containerfile_directives:
            self.debug('Already collecting containerfile directives.')
            return

        self.debug('Starting collection of directives for new container file.')

        self.containerfile_directives = self._get_base_containerfile_directives()

    def flush_containerfile_directives(self) -> None:
        self.debug('Closing collection of directives for a container file.')

        self.containerfile_directives = []

    def prepare_command(self) -> tuple[Command, Command]:
        """
        Prepare installation command for bootc
        """
        assert self.guest.facts.sudo_prefix is not None  # Narrow type

        command = Command('bootc')

        if self.guest.facts.sudo_prefix:
            command = Command(self.guest.facts.sudo_prefix, 'bootc')

        return command, Command('')

    def _get_current_bootc_image(self) -> str:
        """Get the current bootc image running on the system"""

        command, _ = self.prepare_command()
        command += Command('status', '--json')

        if not (output := self.guest.execute(command, silent=True).stdout):
            raise tmt.utils.PrepareError("Failed to get current bootc status: empty output.")

        try:
            host = BootcHost.from_json(output)
        except tmt.utils.SpecificationError as error:
            raise tmt.utils.PrepareError("Failed to parse bootc status JSON.") from error

        if (status := host.status) is None:
            raise tmt.utils.PrepareError("Missing 'status' key in bootc output.")

        if (booted := status.booted) is None:
            raise tmt.utils.PrepareError("Missing 'booted' key in bootc status.")

        if (image_status := booted.image) is None:
            raise tmt.utils.PrepareError("Missing 'image' key in bootc booted entry.")

        return image_status.image.image

    def _get_base_containerfile_directives(self) -> list[str]:
        # In dry run mode, return an empty list because _get_current_bootc_image()
        # would fail - it executes a command on the guest. The build is skipped
        # anyway via the dry-run guard in build_container().
        if self.guest.is_dry_run:
            return []

        bootc_image = self._get_current_bootc_image()

        if bootc_image.startswith(LOCALHOST_BOOTC_IMAGE_PREFIX):
            return [f'FROM containers-storage:{bootc_image}']

        return [f'FROM {bootc_image}']

    def check_presence(self, *installables: Installable) -> ShellScript:
        return self.aux_engine.check_presence(*installables)

    def install(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.install(*installables, options=options)
        self.containerfile_directives.append(f'RUN {script}')
        return script

    def reinstall(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.reinstall(*installables, options=options)
        self.containerfile_directives.append(f'RUN {script}')
        return script

    def install_debuginfo(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.install_debuginfo(*installables, options=options)
        self.containerfile_directives.append(f'RUN {script}')
        return script

    def refresh_metadata(self) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.refresh_metadata()
        self.containerfile_directives.append(f'RUN {script}')
        return script

    def enable_repository(self, *repo_ids: str) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.enable_repository(*repo_ids)
        self.containerfile_directives.append(f'RUN {script}')
        return script

    def disable_repository(self, *repo_ids: str) -> ShellScript:
        self.open_containerfile_directives()

        script = self.aux_engine.disable_repository(*repo_ids)
        self.containerfile_directives.append(f'RUN {script}')
        return script


@provides_package_manager('bootc')
class Bootc(PackageManager[BootcEngine]):
    NAME = 'bootc'

    _engine_class = BootcEngine

    # Needs to be bigger than priorities of `yum`, `dnf`, `dnf5` and `rpm-ostree`.
    probe_priority = 130

    @classmethod
    def get_probe_command(cls, *, sudo_prefix: str) -> Command:
        """Probe bootc status using the guest's privilege escalation prefix."""

        command = Command('bootc', 'status', '--format', 'yaml')

        if sudo_prefix:
            command = Command(sudo_prefix) + command

        return ShellScript(
            f"""
            type bootc || exit 1
            status=$({command}) || exit 1
            ! echo "$status" | grep -e 'booted: null' -e 'image: null'
            """
        ).to_shell_command()

    def extract_package_name_from_package_manager_output(self, output: str) -> Iterator[str]:
        return self.guest.bootc_builder.extract_package_name_from_package_manager_output(output)

    def check_presence(self, *installables: Installable) -> dict[Installable, bool]:
        if not installables:
            return {}

        script = self.engine.check_presence(*installables)
        output = self.guest.execute(script)

        results: dict[Installable, bool] = dict.fromkeys(installables, True)
        missing = {line.strip() for line in (output.stdout or '').splitlines() if line.strip()}

        for installable in installables:
            if str(installable) in missing:
                results[installable] = False

        return results

    def build_container(self) -> Optional[CommandOutput]:
        # Skip in dry run mode
        if self.guest.is_dry_run:
            return None

        if not self.engine.containerfile_directives:
            self.debug("No Containerfile directives to build container image, skipping build.")
            return None

        image_tag = f"{LOCALHOST_BOOTC_IMAGE_PREFIX}/bootc/{uuid.uuid4()}"

        # Write the final Containerfile
        with self.guest.mkdtemp() as containerfile_dir:
            containerfile_path = Path(containerfile_dir, 'Containerfile')

            containerfile = '\n'.join(self.engine.containerfile_directives)

            base_image = self.engine._get_current_bootc_image()

            try:
                # First try if image is available in container registries.
                # Next try the local container storage.
                # As the last resort, copy the booted image to the local container storage.
                # Note that the last method will be used when `bootc` provision plugin
                # is used, where the container image is built on the machine running `tmt`.
                # We cannot use the last method by default because it does not preserve
                # all the container image layers, see
                # https://github.com/bootc-dev/bootc/issues/1259 for more information.
                self.guest.execute(
                    ShellScript(
                        f'{self.guest.facts.sudo_prefix} {tmt.utils.DEFAULT_SHELL} -c "('
                        f'  ( podman pull {base_image} || podman pull containers-storage:{base_image} )'  # noqa: E501
                        f'  || bootc image copy-to-storage --target {base_image}'
                        ')"'
                    )
                )
                # Write Containerfile via push() to avoid exceeding
                # the OS ARG_MAX limit on the SSH command line.
                local_containerfile = self.guest.guest_workdir / 'Containerfile'
                local_containerfile.write_text(containerfile)
                self.guest.push(
                    source=local_containerfile,
                    destination=containerfile_path,
                    options=TransferOptions(
                        recursive=False,
                        compress=True,
                    ),
                )

                self.debug(f"containerfile content: {containerfile}")
                # Build the container image
                self.info("package", "building container image with dependencies", color="green")

                assert self.guest.parent is not None

                # Mount run_workdir so scripts have access to tmt files during build.
                # Use :Z for SELinux private label.
                build_output = self.guest.execute(
                    ShellScript(
                        f'{self.guest.facts.sudo_prefix} podman build -v {self.guest.run_workdir}:{self.guest.run_workdir}:Z -t {image_tag} -f {containerfile_path} {self.guest.run_workdir}'  # noqa: E501
                    )
                )

                # Switch to the new image for next boot
                self.info("package", f"switching to new image {image_tag}", color="green")

                bootc_command, _ = self.engine.prepare_command()
                bootc_command += Command('switch', '--transport', 'containers-storage', image_tag)
                self.guest.execute(bootc_command)

                # Reboot into the new image
                self.info("package", "rebooting to apply new image", color="green")
                self.guest.reboot()

                return build_output

            finally:
                # Reset containerfile directives
                self.engine.flush_containerfile_directives()

    def refresh_metadata(self) -> CommandOutput:
        self.engine.refresh_metadata()

        return self.build_container() or CommandOutput(stdout=None, stderr=None)

    def install(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> CommandOutput:
        options = options or Options()
        to_install = self._check_first_filter(*installables, options=options, present=False)

        if not to_install:
            if options.check_first:
                self.debug(
                    'packages already installed, skipping '
                    + fmf.utils.listed(sorted(str(i) for i in installables))
                )
            return CommandOutput(stdout=None, stderr=None)

        if options.check_first and len(to_install) < len(installables):
            skipped = sorted(str(i) for i in installables if i not in to_install)
            self.debug('packages already installed, skipping ' + fmf.utils.listed(skipped))

        no_check_options = dataclasses.replace(options, check_first=False)
        self.engine.install(*to_install, options=no_check_options)

        return CommandOutput(stdout=None, stderr=None)

    def reinstall(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> CommandOutput:
        self.engine.reinstall(*installables, options=options)

        return CommandOutput(stdout=None, stderr=None)

    def install_debuginfo(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> CommandOutput:
        self.engine.install_debuginfo(*installables, options=options)
        return CommandOutput(stdout=None, stderr=None)

    def install_local(
        self,
        *installables: Installable,
        options: Optional[Options] = None,
    ) -> CommandOutput:

        options = options or Options()
        options.check_first = False
        self.engine.install(*installables, options=options)
        self.engine.reinstall(*installables, options=options)

        return CommandOutput(stdout=None, stderr=None)

    def assert_config_manager(self) -> None:
        self.guest.bootc_builder.assert_config_manager()

    def enable_repository(self, *repo_ids: str) -> None:
        if not repo_ids:
            return

        self.assert_config_manager()
        self.info('enable repo', fmf.utils.listed(repo_ids), color='green', level=1)
        self.engine.enable_repository(*repo_ids)

    def disable_repository(self, *repo_ids: str) -> None:
        if not repo_ids:
            return

        self.assert_config_manager()
        self.info('disable repo', fmf.utils.listed(repo_ids), color='green', level=1)
        self.engine.disable_repository(*repo_ids)

    def finalize_installation(self) -> CommandOutput:
        """
        Coordinate installation process through containerfile building and switching
        """
        return self.build_container() or CommandOutput(stdout=None, stderr=None)
