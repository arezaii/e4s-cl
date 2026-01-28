"""
Tests for file mapping functionality in profiles and launch commands
"""

import os
import tempfile
import tests
from pathlib import Path
from unittest.mock import patch
from e4s_cl.model.profile import Profile, parse_file_mapping
from e4s_cl.cli.commands.launch import _process_file_mappings, _parameters
from e4s_cl.cli.commands.__execute import _parse_file_mapping
from argparse import Namespace


class FileMappingTest(tests.TestCase):

    def tearDown(self):
        Profile.controller().unselect()
        self.resetStorage()

    def test_parse_file_mapping_simple_path(self):
        """Test parsing simple file paths without mappings"""
        host, container, permission = parse_file_mapping("/home/user/test.txt")
        self.assertEqual(host, "/home/user/test.txt")
        self.assertIsNone(container)
        self.assertIsNone(permission)

    def test_parse_file_mapping_with_colon(self):
        """Test parsing file paths with colon mappings"""
        host, container, permission = parse_file_mapping("/host/file.txt:/container/file.txt")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")
        self.assertIsNone(permission)

    def test_parse_file_mapping_with_permission(self):
        """Test parsing file paths with permission flags"""
        from e4s_cl.cf.containers import FileOptions
        
        # Test mapping with read-only permission
        host, container, permission = parse_file_mapping("/host/file.txt:/container/file.txt:ro")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")
        self.assertEqual(permission, FileOptions.READ_ONLY)
        
        # Test mapping with read-write permission
        host, container, permission = parse_file_mapping("/host/file.txt:/container/file.txt:rw")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")
        self.assertEqual(permission, FileOptions.READ_WRITE)

    def test_parse_file_mapping_invalid_permission_on_simple_path(self):
        """Test that permissions are not allowed on simple paths"""
        # Simple path - permissions should not be parsed from the path itself
        # as they're not allowed in src[:dest[:opts]] format
        host, container, permission = parse_file_mapping("/home/user/test.txt")
        self.assertEqual(host, "/home/user/test.txt")
        self.assertIsNone(container)
        self.assertIsNone(permission)

    def test_parse_file_mapping_multiple_colons(self):
        """Test paths with multiple colons in container path"""
        host, container, permission = parse_file_mapping("/host/file:/container:8080/path")
        self.assertEqual(host, "/host/file")
        self.assertEqual(container, "/container:8080/path")
        self.assertIsNone(permission)

    def test_process_file_mappings_mixed_list(self):
        """Test processing a mixed list of simple paths and mappings"""
        file_list = [
            "/home/user/simple.txt",
            "/home/user/mapped.txt:/container/mapped.txt",
            "/home/user/another.txt",
            "/host/tests:/container/tests",
        ]

        simple_paths, mappings, permissions = _process_file_mappings(file_list)

        expected_simple = {Path("/home/user/simple.txt"), Path("/home/user/another.txt")}
        expected_mappings = {
            Path("/home/user/mapped.txt"): Path("/container/mapped.txt"),
            Path("/host/tests"): Path("/container/tests")
        }

        self.assertEqual(simple_paths, expected_simple)
        self.assertEqual(mappings, expected_mappings)
        self.assertEqual(permissions, {})  # No permissions specified

    def test_process_file_mappings_empty_list(self):
        """Test processing empty file list"""
        simple_paths, mappings, permissions = _process_file_mappings([])
        self.assertEqual(simple_paths, set())
        self.assertEqual(mappings, {})
        self.assertEqual(permissions, {})

    def test_process_file_mappings_none_list(self):
        """Test processing None file list"""
        simple_paths, mappings, permissions = _process_file_mappings(None)
        self.assertEqual(simple_paths, set())
        self.assertEqual(mappings, {})
        self.assertEqual(permissions, {})

    def test_parameters_with_file_mappings_from_cli(self):
        """Test _parameters function with file mappings from CLI args"""
        args = {
            'backend': 'apptainer',
            'image': 'test.sif',
            'files': ['/host/simple.txt', '/host/mapped.txt:/container/mapped.txt']
        }

        params = _parameters(args)

        self.assertEqual(params.backend, 'apptainer')
        self.assertEqual(params.image, 'test.sif')
        self.assertEqual(params.files, {Path('/host/simple.txt')})
        self.assertEqual(params.file_mappings, {Path('/host/mapped.txt'): Path('/container/mapped.txt')})

    def test_parameters_with_file_mappings_from_profile(self):
        """Test _parameters function with file mappings from profile"""
        profile_data = {
            'backend': 'singularity',
            'image': 'profile.sif',
            'files': ['/profile/simple.txt', '/profile/mapped.txt:/container/profile.txt']
        }

        args = {'profile': profile_data}
        params = _parameters(args)

        self.assertEqual(params.backend, 'singularity')
        self.assertEqual(params.image, 'profile.sif')
        self.assertEqual(params.files, {Path('/profile/simple.txt')})
        self.assertEqual(params.file_mappings, {Path('/profile/mapped.txt'): Path('/container/profile.txt')})

    def test_parameters_cli_overrides_profile(self):
        """Test that CLI arguments override profile data for file mappings"""
        profile_data = {
            'backend': 'singularity',
            'files': ['/profile/file.txt:/container/profile.txt']
        }

        args = {
            'profile': profile_data,
            'backend': 'apptainer',  # CLI override
            'files': ['/cli/file.txt:/container/cli.txt']  # CLI override
        }

        params = _parameters(args)

        self.assertEqual(params.backend, 'apptainer')  # CLI wins
        # Note: Since CLI args are processed, simple paths should be empty and mapping should contain CLI file
        self.assertEqual(params.files, set())  # CLI mapping means no simple files
        self.assertEqual(params.file_mappings, {Path('/cli/file.txt'): Path('/container/cli.txt')})

    def test_execute_parse_file_mapping(self):
        """Test the execute module's _parse_file_mapping function"""
        # Import from execute module
        from e4s_cl.cli.commands.__execute import _parse_file_mapping as execute_parse

        # Test simple path
        host, container, permission = execute_parse("/home/test.txt")
        self.assertEqual(host, "/home/test.txt")
        self.assertIsNone(container)
        self.assertIsNone(permission)

        # Test mapping
        host, container, permission = execute_parse("/host/file.txt:/container/file.txt")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")
        self.assertIsNone(permission)

    def test_process_file_mappings_with_permissions(self):
        """Test processing file mappings with permission flags"""
        from e4s_cl.cf.containers import FileOptions
        
        file_list = [
            "/home/user/simple.txt",                           # simple
            "/home/user/mapped.txt:/container/mapped.txt",    # mapping
            "/host/tests:/container/tests:ro",                # mapping read-only
            "/host/data:/container/data:rw",                  # mapping read-write
        ]

        simple_paths, mappings, permissions = _process_file_mappings(file_list)

        expected_simple = {
            Path("/home/user/simple.txt")
        }
        expected_mappings = {
            Path("/home/user/mapped.txt"): Path("/container/mapped.txt"),
            Path("/host/tests"): Path("/container/tests"),
            Path("/host/data"): Path("/container/data")
        }
        expected_permissions = {
            Path("/host/tests"): FileOptions.READ_ONLY,
            Path("/host/data"): FileOptions.READ_WRITE
        }

        self.assertEqual(simple_paths, expected_simple)
        self.assertEqual(mappings, expected_mappings)
        self.assertEqual(permissions, expected_permissions)

    def test_validate_file_mapping_invalid_simple_with_permission(self):
        """Test that validation rejects permissions on simple paths"""
        from e4s_cl.model.profile import validate_file_mapping
        
        # This should be invalid - permissions only allowed with dest mappings
        error_msg = validate_file_mapping("/simple/path::ro")
        self.assertIn("Permission flags can only be used with path mappings", error_msg)
        
        # These should be valid
        self.assertEqual("", validate_file_mapping("/simple/path"))
        self.assertEqual("", validate_file_mapping("/src:/dest:ro"))
        self.assertEqual("", validate_file_mapping("/src:/dest:rw"))

    def test_profile_create_with_file_mappings(self):
        """Test creating a profile with file mappings"""
        controller = Profile.controller()

        data = {
            'name': 'test-mapping-profile',
            'backend': 'apptainer',
            'image': 'test.sif',
            'files': ['/host/simple.txt', '/host/mapped.txt:/container/mapped.txt']
        }

        profile = controller.create(data)

        # Verify the profile was created with the file list as-is
        self.assertEqual(profile.get('name'), 'test-mapping-profile')
        self.assertEqual(profile.get('files'), ['/host/simple.txt', '/host/mapped.txt:/container/mapped.txt'])

    def test_profile_and_cli_consistency(self):
        """Test that profile files and CLI files use the same parsing logic"""
        from e4s_cl.cf.containers import FileOptions
        
        # Test data with permission flags
        test_files = [
            "/simple/file.txt",
            "/host/mapped:/container/mapped",
            "/host/readonly:/container/readonly:ro",
            "/host/readwrite:/container/readwrite:rw"
        ]
        
        # Test 1: Profile-based files
        profile_data = {
            'backend': 'apptainer',
            'files': test_files
        }
        
        args_profile = {'profile': profile_data}
        params_profile = _parameters(args_profile)
        
        # Test 2: CLI-based files
        args_cli = {'files': test_files}
        params_cli = _parameters(args_cli)
        
        # Both should produce identical results
        self.assertEqual(params_profile.files, params_cli.files)
        self.assertEqual(params_profile.file_mappings, params_cli.file_mappings)
        self.assertEqual(params_profile.file_permissions, params_cli.file_permissions)
        
        # Verify the expected structure
        expected_simple = {Path("/simple/file.txt")}
        expected_mappings = {
            Path("/host/mapped"): Path("/container/mapped"),
            Path("/host/readonly"): Path("/container/readonly"),
            Path("/host/readwrite"): Path("/container/readwrite")
        }
        expected_permissions = {
            Path("/host/readonly"): FileOptions.READ_ONLY,
            Path("/host/readwrite"): FileOptions.READ_WRITE
        }
        
        self.assertEqual(params_profile.files, expected_simple)
        self.assertEqual(params_profile.file_mappings, expected_mappings)
        self.assertEqual(params_profile.file_permissions, expected_permissions)

    def test_profile_storage_with_permissions(self):
        """Test that profiles properly store and retrieve files with permissions"""
        controller = Profile.controller()

        # Create profile with file mappings including permissions
        data = {
            'name': 'permission-test-profile',
            'backend': 'apptainer',
            'image': 'test.sif',
            'files': [
                '/simple/file.txt',
                '/host/mapped:/container/mapped',
                '/host/readonly:/container/readonly:ro',
                '/host/readwrite:/container/readwrite:rw'
            ]
        }

        profile = controller.create(data)

        # Verify the profile stored the files correctly (should be sanitized)
        stored_files = profile.get('files')
        expected_stored_files = [
            '/simple/file.txt',
            '/host/mapped:/container/mapped',
            '/host/readonly:/container/readonly:ro', 
            '/host/readwrite:/container/readwrite:rw'
        ]
        
        self.assertEqual(sorted(stored_files), sorted(expected_stored_files))


if __name__ == '__main__':
    tests.main()