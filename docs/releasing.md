# Releasing

Versions follow [Semantic Versioning](https://semver.org). The public interface is the
tools and their inputs, the settings, the commands and the vault format. Before 1.0.0, a
minor version may break it, and the release notes say so.

Nobody edits a version by hand:

1. Merge pull requests with [Conventional Commit](https://www.conventionalcommits.org) titles.
   `fix` raises the patch version and `feat` the minor version.
2. [release-please](https://github.com/googleapis/release-please) keeps a release pull request
   open with the next version and changelog.
3. Write `docs/releases/VERSION.md` in a normal pull request: two or three plain sentences about
   what is new, and what people must do to update. The release pull request can't be merged
   without it. If the next version changes, rename the file.
4. Try the image `edge` on a real NAS, as described below.
5. Merging the release pull request tags the release and puts your summary above the list of
   changes. The same workflow publishes the Python package and the container image, each with a
   signed record of where it was built.

GitHub doesn't run checks on a pull request that a workflow opened with its default token.
Close and reopen the release pull request to start them.

## Try it before the release

Every merge to `main` that passes the checks in `ci.yml` publishes the image `edge`. The macOS
check runs apart, so look at its result too before you release. Copy the folder `scripts`
to a machine like the ones people use, such as a NAS with hard disks, and run:

```sh
docker pull ghcr.io/borjaouterelo/wikianywhere:edge
scripts/try-image.sh
```

It starts the image with an empty wiki, saves four pages at the same time, finds each of them and
removes the container and the wiki. It opens no port and never touches your real wiki. If it
fails, fix that before you release. `edge` is for testing: it can break, and the version it
reports is the last release.

## One-time setup

- In the repository's Actions settings, allow workflows to create pull requests.
- On PyPI, add a [trusted publisher](https://docs.pypi.org/trusted-publishers/) for the project
  `wikianywhere`, the workflow `release.yml` and the environment `pypi`. Then set the repository
  variable `PUBLISH_TO_PYPI` to `true`. Until then, that step is skipped.
- Turn on private vulnerability reporting.
- Protect `main`: require the checks named `ci` and `title`, and allow only squash merges.
