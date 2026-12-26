"""Fixed TCP relay: the only lab container reachable from the host.

Each listening port maps to one hard-coded lab container. It cannot be told to
connect anywhere else.
"""

import asyncio

ROUTES = {
    8101: ("juice", 3000),
    8102: ("control-a", 8080),
    8103: ("control-b", 8080),
}


async def pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except OSError:
        pass
    finally:
        writer.close()


def handler(host: str, port: int):
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            up_reader, up_writer = await asyncio.open_connection(host, port)
        except OSError:
            writer.close()
            return
        await asyncio.gather(pipe(reader, up_writer), pipe(up_reader, writer))

    return handle


async def main() -> None:
    servers = [await asyncio.start_server(handler(*dst), "0.0.0.0", src) for src, dst in ROUTES.items()]
    await asyncio.gather(*(s.serve_forever() for s in servers))


asyncio.run(main())
