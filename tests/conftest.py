"""Provide subprocess test fixtures."""

import socketserver
import threading
import time

import pytest

pytest_plugins = ["pytester"]


@pytest.fixture(autouse=True)
def pytester_output_encoding(monkeypatch):
    """Use the same encoding as pytester when it reads subprocess output."""
    monkeypatch.setenv("PYTHONIOENCODING", "utf-8")


class FakeConsole:
    """Консоль DUT для тестов: TCP-сервер, который ведёт себя как shell с эхом и отвечает по таблице команд.

    Команды в строке разделяются "; ". echo понимает $? и снимает кавычки, sleep зависает до Ctrl-C,
    poweroff закрывает соединение.

    Остальное берётся из commands: {команда: (вывод, код[, задержка])}.
    """

    def __init__(self, commands=None, echo=True, newline="\r\n"):
        self.commands = {"true": ("", 0), "false": ("", 1)}
        self.commands.update(commands or {})
        self.echo = echo
        self.newline = newline
        self.received = bytearray()

        console = self

        class Handler(socketserver.BaseRequestHandler):
            def handle(self):
                try:
                    console._serve(self.request)
                except OSError:
                    pass  # клиент оборвал соединение

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True).start()

    def stop(self):
        self.server.shutdown()
        self.server.server_close()

    def _serve(self, conn):
        conn.sendall(b"$ ")
        line = bytearray()
        hanging = False
        last_code = 0
        while True:
            byte = conn.recv(1)
            if not byte:
                return
            self.received += byte
            if byte == b"\x03":
                conn.sendall(b"^C\r\n$ ")
                line.clear()
                hanging = False
                last_code = 130
                continue
            if byte != b"\n":
                line += byte
                continue
            text = line.decode()
            line.clear()
            if self.echo:
                conn.sendall((text + self.newline).encode())
            if hanging:
                continue  # команда ещё выполняется, ввод не читается
            for part in text.split("; "):
                result = self._execute(part, last_code)
                if result is None:
                    hanging = True
                    break
                if result == "poweroff":
                    conn.close()
                    return
                output, last_code, delay = result
                time.sleep(delay)
                conn.sendall(output.replace("\n", self.newline).encode())
            if not hanging:
                conn.sendall(b"$ ")

    def _execute(self, command, last_code):
        if command.startswith("echo "):
            return command[5:].replace("$?", str(last_code)).replace('"', "") + "\n", 0, 0
        if command.startswith("sleep "):
            return None
        if command == "poweroff":
            return "poweroff"
        if command not in self.commands:
            return f"sh: {command}: not found\n", 127, 0
        output, code, *delay = self.commands[command]
        return output, code, delay[0] if delay else 0


@pytest.fixture
def console():
    started = []

    def make(commands=None, echo=True, newline="\r\n"):
        c = FakeConsole(commands, echo, newline)
        started.append(c)
        return c

    yield make
    for c in started:
        c.stop()
