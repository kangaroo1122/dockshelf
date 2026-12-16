"""Build local filter labels from repository names without inspecting image contents."""

import re
from collections import Counter

_CATEGORIES = {
    "数据库": "postgres mysql mariadb mongo couchdb clickhouse-server influxdb neo4j cassandra",
    "缓存": "redis memcached valkey",
    "开发环境": "python node golang openjdk eclipse-temurin ruby php rust maven gradle gcc dotnet",
    "Web 服务": "nginx httpd caddy traefik haproxy tomcat",
    "基础系统": "alpine ubuntu debian fedora centos busybox rockylinux amazonlinux archlinux",
    "消息队列": "rabbitmq kafka nats activemq",
    "搜索与监控": "elasticsearch kibana logstash prometheus grafana",
}
_BY_NAME = {name: category for category, names in _CATEGORIES.items() for name in names.split()}


def split_repository(repo):
    """Separate a registry host (including port), project path, and leaf name."""
    first, slash, rest = repo.partition("/")
    explicit = slash and (first == "localhost" or "." in first or ":" in first)
    registry = first if explicit else "docker.io"
    namespace, _, name = (rest if explicit else repo).rpartition("/")
    return registry, namespace, name


def group_labels(images):
    """Return one set of labels per distinct repository. Tags never affect groups."""
    repos = {item.repo for item in images if item.repo and not item.dangling}
    # Count distinct names, not tags. Keep the full path to isolate private projects.
    stems = {}
    for repo in repos:
        scope, slash, name = repo.rpartition("/")
        stems[repo] = scope + slash + re.split(r"[-_.]", name, maxsplit=1)[0]
    counts = Counter(stems.values())
    labels = {}
    for repo, stem in stems.items():
        registry, namespace, name = split_repository(repo)
        scope = repo.rpartition("/")[0]
        family = stem + "…" if counts[stem] > 1 else repo
        if registry == "docker.io" and namespace in ("", "library"):
            smart = _BY_NAME.get(name, family)
        elif namespace:
            smart = scope
        else:
            smart = registry
        labels[repo] = {"smart": smart, "registry": registry, "prefix": family, "repo": repo}
    return labels
