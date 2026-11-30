"""Work test setup for an online host with a local folder."""

import socket

from kadan.api.pydantic_models.work import WorkMachineRegister
from kadan.api.services import LocalServices
from kadan.work.client import LEGACY_HOST_MACHINE_ID


async def register_work_host(services: LocalServices) -> None:
    await services.work.register_machine(
        WorkMachineRegister(
            id=LEGACY_HOST_MACHINE_ID,
            role="host",
            hostname=socket.gethostname(),
            os="linux",
        )
    )
