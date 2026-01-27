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
        host, container = parse_file_mapping("/home/user/test.txt")
        self.assertEqual(host, "/home/user/test.txt")
        self.assertIsNone(container)

    def test_parse_file_mapping_with_colon(self):
        """Test parsing file paths with colon mappings"""
        host, container = parse_file_mapping("/host/file.txt:/container/file.txt")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")

    def test_parse_file_mapping_windows_path(self):
        """Test that Windows paths are not split on drive colon"""
        host, container = parse_file_mapping("C:/Users/test.txt")
        self.assertEqual(host, "C:/Users/test.txt")
        self.assertIsNone(container)

    def test_parse_file_mapping_spaces(self):
        """Test parsing paths with spaces"""
        host, container = parse_file_mapping("/path with spaces:/container/path with spaces")
        self.assertEqual(host, "/path with spaces")
        self.assertEqual(container, "/container/path with spaces")

    def test_parse_file_mapping_multiple_colons(self):
        """Test paths with multiple colons in container path"""
        host, container = parse_file_mapping("/host/file:/container:8080/path")
        self.assertEqual(host, "/host/file")
        self.assertEqual(container, "/container:8080/path")

    def test_process_file_mappings_mixed_list(self):
        """Test processing a mixed list of simple paths and mappings"""
        file_list = [
            "/home/user/simple.txt",
            "/home/user/mapped.txt:/container/mapped.txt",
            "/home/user/another.txt",
            "/host/tests:/container/tests",
        ]

        simple_paths, mappings = _process_file_mappings(file_list)

        expected_simple = {Path("/home/user/simple.txt"), Path("/home/user/another.txt")}
        expected_mappings = {
            Path("/home/user/mapped.txt"): Path("/container/mapped.txt"),
            Path("/host/tests"): Path("/container/tests")
        }

        self.assertEqual(simple_paths, expected_simple)
        self.assertEqual(mappings, expected_mappings)

    def test_process_file_mappings_empty_list(self):
        """Test processing empty file list"""
        simple_paths, mappings = _process_file_mappings([])
        self.assertEqual(simple_paths, set())
        self.assertEqual(mappings, {})

    def test_process_file_mappings_none_list(self):
        """Test processing None file list"""
        simple_paths, mappings = _process_file_mappings(None)
        self.assertEqual(simple_paths, set())
        self.assertEqual(mappings, {})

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
        host, container = execute_parse("/home/test.txt")
        self.assertEqual(host, "/home/test.txt")
        self.assertIsNone(container)

        # Test mapping
        host, container = execute_parse("/host/file.txt:/container/file.txt")
        self.assertEqual(host, "/host/file.txt")
        self.assertEqual(container, "/container/file.txt")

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

    def test_profile_file_mappings_in_launch_parameters(self):
        """Test that profile file mappings are processed correctly in launch parameters"""
        controller = Profile.controller()

        # Create profile with file mappings
        data = {
            'name': 'mapping-test',
            'backend': 'apptainer',
            'image': 'test.sif',
            'files': ['/host/simple.txt', '/host/data.txt:/container/input.txt', '/host/tests:/tests']
        }

        profile = controller.create(data)
        controller.select(profile)

        # Test parameters processing - use profile dict directly
        args = {'profile': data}  # Use data dict instead of profile.data
        params = _parameters(args)

        expected_files = {Path('/host/simple.txt')}
        expected_mappings = {
            Path('/host/data.txt'): Path('/container/input.txt'),
            Path('/host/tests'): Path('/tests')
        }

        self.assertEqual(params.files, expected_files)
        self.assertEqual(params.file_mappings, expected_mappings)


if __name__ == '__main__':
    tests.main()