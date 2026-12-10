"""Tests run against a throwaway home folder, never the user's keys or leads."""
import os
import tempfile

_home = tempfile.mkdtemp(prefix="clientbean-test-")
os.environ["CLIENTBEAN_HOME"] = _home
os.environ["DATABASE_URL"] = f"sqlite:///{_home}/test.db".replace("\\", "/")
os.environ["JWT_SECRET_KEY"] = "test-secret-" + "x" * 40
