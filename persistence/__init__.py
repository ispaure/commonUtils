"""Public exports; implementations live in atomic."""

# ----------------------------------------------------------------------------------------------------------------------
# AUTHORSHIP INFORMATION - THIS FILE BELONGS TO MARC-ANDRE VOYER HELPER FUNCTIONS CODEBASE

__author__ = 'Marc-André Voyer'
__copyright__ = 'Copyright (C) 2020-2026, Marc-André Voyer'
__license__ = "MIT License"
__maintainer__ = 'Marc-André Voyer'
__email__ = 'marcandre.voyer@gmail.com'
__status__ = 'Production'

# ----------------------------------------------------------------------------------------------------------------------

from .atomic import (promote_path, atomic_write_bytes, atomic_write_json, retry_sharing_violations)

__all__ = ['promote_path', 'atomic_write_bytes', 'atomic_write_json', 'retry_sharing_violations']
