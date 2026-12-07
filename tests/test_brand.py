"""The kit's names in one place: the repository's address agrees with the manifest's."""
import json
import unittest

from hitw import brand

from . import support


class TheRepository(unittest.TestCase):

    def test_the_repository_is_the_manifests_and_ends_in_the_kits_name(self):
        plugin = json.loads((support.ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
        self.assertEqual(brand.REPOSITORY, plugin["repository"])
        self.assertTrue(brand.REPOSITORY.endswith("/" + brand.NAME))

    def test_the_repository_is_an_https_address_with_no_trailing_slash(self):
        self.assertTrue(brand.REPOSITORY.startswith("https://"))
        self.assertFalse(brand.REPOSITORY.endswith("/"))


if __name__ == "__main__":
    unittest.main()
