"""
Profile data model.
"""

from pathlib import Path
from e4s_cl import logger
from e4s_cl.error import ProfileSelectionError
from e4s_cl.mvc.model import Model
from e4s_cl.mvc.controller import Controller
from e4s_cl.cf.storage.levels import USER_STORAGE

LOGGER = logger.get_logger(__name__)


def attributes():
    return {
        'name': {
            'primary_key': True,
            'type': 'string',
            'unique': True,
            'description': 'profile name',
        },
        "wi4mpi": {
            'type': 'string',
            'description': 'root of the wi4mpi installation to use (optional)',
        },
        'backend': {
            'type': 'string',
            'description': 'container backend technology',
        },
        'image': {
            'type': 'string',
            'description': 'image identifier',
        },
        'files': {
            'type': 'list',
            'description': 'files to bind in the container',
        },
        'libraries': {
            'type': 'list',
            'description': 'libraries to bind in the container',
        },
        'source': {
            'type': 'string',
            'description': 'script to source before execution (optional)',
        },
    }


def parse_file_mapping(file_spec: str) -> tuple:
    """Parse a file specification following apptainer src[:dest[:opts]] format.

    Args:
        file_spec: Either a simple path "src", "src:dest" mapping, or
                   "src:dest:opts" mapping with options (ro/rw)

    Returns:
        tuple: (host_path, container_path, permission) where container_path
               is None if no mapping, and permission is None if not specified
    """
    from e4s_cl.cf.containers import FileOptions
    
    # Check if this looks like a path mapping (contains colon)
    if ':' in file_spec:
        parts = file_spec.split(':', 2)  # Split into max 3 parts
        host_path = parts[0].strip()
        container_path = parts[1].strip()
        
        # Check if there's a permission flag (only valid with dest)
        permission = None
        if len(parts) == 3:
            perm_flag = parts[2].strip().lower()
            if perm_flag == 'ro':
                permission = FileOptions.READ_ONLY
            elif perm_flag == 'rw':
                permission = FileOptions.READ_WRITE
            else:
                # Invalid permission flag will be caught by validation
                permission = perm_flag
                
        return (host_path, container_path, permission)
    else:
        # Simple path - bind in place, no options allowed
        return (file_spec, None, None)


def validate_file_mapping(file_spec: str) -> str:
    """Validate a file mapping specification and return a helpful error message
    if invalid.
    
    Args:
        file_spec: File specification to validate
        
    Returns:
        Empty string if valid, error message if invalid
    """
    from e4s_cl.cf.containers import FileOptions
    
    if not file_spec or not file_spec.strip():
        return "Empty file specification"
        
    file_spec = file_spec.strip()
    
    # Parse the mapping
    host_path, container_path, permission = parse_file_mapping(file_spec)
    
    # Validate host path
    if not host_path or not host_path.strip():
        return f"Invalid host path in mapping: '{file_spec}'"
        
    # If it's a mapping, validate container path too
    if container_path is not None:
        if not container_path or not container_path.strip():
            return f"Invalid container path in mapping: '{file_spec}'"
            
        # Check for absolute container paths (recommended)
        if not container_path.startswith('/'):
            LOGGER.warning("Container path should be absolute: '%s' in "
                          "mapping '%s'", container_path, file_spec)
                          
        # Validate permission flag if present (only valid with dest)
        if permission is not None and not isinstance(permission, int):
            return (f"Invalid permission flag '{permission}' in mapping "
                    f"'{file_spec}'. Use 'ro' for read-only or 'rw' for "
                    f"read-write.")
    else:
        # Simple path - no permissions allowed
        if permission is not None:
            return (f"Permission flags can only be used with path mappings "
                    f"(src:dest:opts format), not simple paths: '{file_spec}'")
    
    return ""


def homogenize_files(data: dict) -> None:
    """Cast all paths to posix-compliant format, preserving path mapping
    syntax"""
    if not isinstance(data, dict) or 'files' not in data:
        return

    def _sanitize(path: str) -> str:
        """Sanitize a path specification, preserving mapping syntax."""
        path = path.strip()
        
        # Validate the file mapping
        error_msg = validate_file_mapping(path)
        if error_msg:
            raise ValueError(f"Invalid file mapping: {error_msg}")
        
        # Parse the mapping to handle all cases
        host_path, container_path, permission = parse_file_mapping(path)
        host_sanitized = Path(host_path.strip()).as_posix()
        
        # Reconstruct the appropriate syntax
        if container_path is not None:
            # This is a src:dest mapping (with optional permission)
            container_sanitized = Path(container_path.strip()).as_posix()
            if permission is not None:
                from e4s_cl.cf.containers import FileOptions
                perm_str = 'ro' if permission == FileOptions.READ_ONLY else 'rw'
                return f"{host_sanitized}:{container_sanitized}:{perm_str}"
            else:
                return f"{host_sanitized}:{container_sanitized}"
        else:
            # This is a simple path (no permissions allowed)
            return host_sanitized

    data['files'] = list(map(_sanitize, data.get('files', [])))


class ProfileController(Controller):
    """Profile data controller."""

    def create(self, data):
        homogenize_files(data)
        return super().create(data)

    def delete(self, keys):
        to_delete = self.one(keys)

        try:
            selected = self.selected()
        except ProfileSelectionError:
            pass
        else:
            if selected == to_delete:
                self.unselect()

        super().delete(keys)

    def select(self, keys):
        """Mark a profile as selected"""
        to_select = self.one(keys)

        if to_select is not None:
            self.storage['selected_profile'] = to_select.eid
        else:
            raise ProfileSelectionError('No matching profile')

    def unselect(self):
        if self.storage.contains({'key': 'selected_profile'}):
            del self.storage['selected_profile']

    def selected(self):
        try:
            selected = self.one(self.storage['selected_profile'])
            if not selected:
                raise KeyError
        except KeyError as key_err:
            raise ProfileSelectionError("No profile selected") from key_err
        else:
            return selected

    def update(self, data, keys):
        homogenize_files(data)
        super().update(data, keys)


class Profile(Model):
    """Profile data controller."""

    __attributes__ = attributes
    __controller__ = ProfileController

    @classmethod
    def controller(cls, storage=USER_STORAGE):
        return cls.__controller__(cls, storage)

    @classmethod
    def selected(cls, storage=USER_STORAGE):
        try:
            return cls.__controller__(cls, storage).selected()
        except ProfileSelectionError:
            return {}
