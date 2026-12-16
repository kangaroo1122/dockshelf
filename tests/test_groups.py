import unittest
from types import SimpleNamespace

from dockshelf.groups import group_labels, split_repository


def labels(*repos):
    return group_labels(SimpleNamespace(repo=repo, dangling=False) for repo in repos)


class GroupTests(unittest.TestCase):
    def test_registry_port_and_nested_project(self):
        self.assertEqual(split_repository("seres-two/quality-job"), ("docker.io", "seres-two", "quality-job"))
        self.assertEqual(split_repository("localhost:5000/team/qa/api"), ("localhost:5000", "team/qa", "api"))
        self.assertEqual(split_repository("[::1]:5000/qa/api"), ("[::1]:5000", "qa", "api"))
        self.assertEqual(split_repository("localhost/api"), ("localhost", "", "api"))
        self.assertEqual(split_repository("python"), ("docker.io", "", "python"))

    def test_smart_groups_use_full_project_paths(self):
        groups = labels("seres-two/quality-statistics-job","seres-two/quality-api","company/quality-api",
                        "a.example:5000/team/qa/redis", "b.example/team/qa/redis","localhost:8000/api")
        self.assertEqual(groups["seres-two/quality-api"]["smart"],"seres-two")
        self.assertEqual(groups["seres-two/quality-statistics-job"]["smart"],"seres-two")
        self.assertEqual(groups["company/quality-api"]["smart"],"company")
        self.assertEqual(groups["a.example:5000/team/qa/redis"]["smart"],"a.example:5000/team/qa")
        self.assertEqual(groups["b.example/team/qa/redis"]["smart"],"b.example/team/qa")
        self.assertEqual(groups["localhost:8000/api"]["smart"],"localhost:8000")

    def test_known_names_and_private_lookalikes(self):
        groups = labels("postgres","mysql","redis","python","docker.io/library/redis","x/python","pythonic","api")
        self.assertEqual(groups["postgres"]["smart"],groups["mysql"]["smart"])
        self.assertEqual(groups["redis"]["smart"],groups["docker.io/library/redis"]["smart"])
        self.assertEqual(groups["python"]["smart"],"开发环境")
        self.assertEqual(groups["x/python"]["smart"],"x")
        self.assertEqual(groups["pythonic"]["smart"],"pythonic")
        self.assertEqual(groups["api"]["smart"],"api")

    def test_prefix_does_not_span_projects_or_confuse_tags(self):
        groups = labels("a/quality-job","a/quality.api","a/quality_worker","b/quality-app","b/quality-app",
                        "other-web","other-api","otherone-api")
        for repo in ["a/quality-job","a/quality.api","a/quality_worker"]:
            self.assertEqual(groups[repo]["prefix"],"a/quality…")
            self.assertEqual(groups[repo]["repo"],repo)
        self.assertEqual(groups["b/quality-app"]["prefix"],"b/quality-app")
        self.assertEqual(groups["other-web"]["smart"],"other…")
        self.assertEqual(groups["otherone-api"]["smart"],"otherone-api")

    def test_no_groups_for_dangling_or_empty_repos(self):
        images = [SimpleNamespace(repo="team/test", dangling=True), SimpleNamespace(repo="",dangling=False)]
        self.assertEqual(group_labels(images),{})
