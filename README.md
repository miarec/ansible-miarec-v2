# Ansible playbooks for MiaRec

These playbooks deploy the MiaRec call recording applications on Linux hosts. For the installation guide, see [Installation of MiaRec on Linux using Ansible](https://www.miarec.com/doc/administration-guide/doc918).

## What the playbooks deploy

| Playbook | What it does |
|---|---|
| `provision-all.yml` | Runs `prepare-hosts.yml` and then `setup-miarec.yml`. |
| `prepare-hosts.yml` | Installs PostgreSQL, PGBouncer, Redis, Apache, Python, and sox, and requests Let's Encrypt certificates for the web hosts. |
| `setup-miarec.yml` | Deploys MiaRec Web with its Celery workers, the MiaRec call recorder, the screen recording controller, and live monitoring. |
| `change-db-password.yml` | Sets a new password for the database user of the applications, and updates the applications. |
| `disable-selinux.yml` | Disables SELinux. |

PGBouncer is optional. To connect the applications to PostgreSQL directly, set `install_pgbouncer: false`.

The roles live in their own repositories. `roles/requirements.yml` lists the roles, and Ansible AWX installs them from that file. The file does not pin role versions, so each install gets the newest version of each role. `collections/requirements.yml` lists the Ansible collections that the playbooks use.


## Inventory groups

The playbooks deploy each component to the hosts of one inventory group:

| Group | Component |
|---|---|
| `db` | PostgreSQL and PGBouncer |
| `redis` | Redis |
| `web` | Apache and MiaRec Web |
| `celery` | Celery workers |
| `celerybeat` | Celery beat scheduler |
| `recorder` | MiaRec call recorder |
| `screen` | Screen recording controller |
| `livemon` | Live monitoring |

One host can belong to several groups. Every host must define `private_ip_address`, and the components connect to each other at these addresses. The playbooks also use the addresses to open each service to the hosts that need it:

- PostgreSQL and PGBouncer accept the application user from the web, Celery, recorder, and screen controller hosts.
- Redis listens on all interfaces when one of these hosts is another host. Otherwise, it listens on `127.0.0.1` only.
- The REST APIs of the recorder and the screen controller answer the web and Celery hosts.

The Let's Encrypt play needs `certbot_domain` or `certbot_domains` on the web hosts.

## Configure the deployment

`group_vars/` holds the default values. To override a value for your site, copy `override_vars/custom.yml.sample` to `override_vars/custom.yml` and edit the copy. Every play loads the file when it exists, and git ignores it.

## Run the playbooks

1. Install the roles. `ansible.cfg` sets `roles.galaxy/` as the roles path.

   ```bash
   ansible-galaxy role install -r roles/requirements.yml
   ```

2. Install the collections.

   ```bash
   ansible-galaxy collection install -r collections/requirements.yml
   ```

3. Run the playbooks.

   ```bash
   ansible-playbook -i <inventory> provision-all.yml
   ```

   To run one part of the deployment, run `prepare-hosts.yml` or `setup-miarec.yml` instead.

`ansible-galaxy` skips a role that `roles.galaxy/` already has. To get the newest roles, delete `roles.galaxy/` and install the roles again.

## Set up the development environment

The repository uses [uv](https://docs.astral.sh/uv/) for the Python tools. `uv.lock` pins Ansible, ansible-lint, yamllint, Molecule, and pre-commit.

1. Install uv.
2. Install the tools into `.venv`.

   ```bash
   uv sync
   ```

3. Install the git hooks. They run yamllint and ansible-lint before each commit.

   ```bash
   uv run pre-commit install
   ```

To run the playbooks with the locked Ansible version, put `uv run` before the commands, for example `uv run ansible-playbook -i <inventory> provision-all.yml`.

## Run the linters

```bash
uv run yamllint .
uv run ansible-lint
```

To run the git hooks on every file, run `uv run pre-commit run --all-files`.

`.yamllint` repeats the yamllint settings that ansible-lint requires, so both tools report the same YAML problems. `.ansible-lint` lists the ansible-lint rules that the repository skips.

## Run the tests

The Molecule scenarios deploy the playbooks to Docker containers that run systemd. Then they run Testinfra tests against the containers. You need Docker.

`MOLECULE_DISTRO` selects the operating system of the containers. The default is `ubuntu2404`. Each value names an image, `ghcr.io/miarec/<distro>-systemd:latest`, and the container and network names end with the value.

| Scenario | Containers |
|---|---|
| `default` | `ansible-miarec-v2-<distro>` runs all components. |
| `decoupled` | One container for each tier, on the `ansible-miarec-v2-dec-<distro>` network: `ansible-miarec-v2-dec-db-<distro>`, `-redis-<distro>`, `-web-<distro>`, `-celery-<distro>`, `-rec-<distro>`, and `-screen-<distro>`. |

```bash
uv run molecule test -s default
MOLECULE_DISTRO=rhel8 uv run molecule test -s decoupled
```

`molecule test` creates the containers and runs the playbooks. It runs the playbooks a second time to check that nothing changes, runs the tests, and removes the containers. To keep the containers between steps, run the steps one at a time:

```bash
uv run molecule converge -s decoupled
uv run molecule verify -s decoupled
uv run molecule destroy -s decoupled
```

Molecule keeps the state of a scenario in one directory for every distro. Before you switch `MOLECULE_DISTRO`, run `molecule destroy` with the value that created the containers. To run two distros of one scenario at the same time, give each run its own `MOLECULE_EPHEMERAL_DIRECTORY`.

Before it runs the playbooks, Molecule installs the roles from `roles/requirements.yml` into `roles.galaxy/`, and the collections from `collections/requirements.yml`. On the RedHat-based distros, the prepare step installs Python 3.12. On RHEL 7, the scenarios build Python 3.11 and sox from source. The scenarios skip the `letsencrypt` tag, because Let's Encrypt cannot issue a certificate for a container. `.config/molecule/config.yml` holds the settings that both scenarios share.

### Tested distros

Both scenarios pass on `ubuntu2404` and `rhel8`, the two values that CI runs. The other values are untested in this repository.

The CI of the `ansible-miarec` repository, which deploys the same roles, tests more values:

- `default` scenario: `ubuntu2204`, `ubuntu2404`, `rockylinux8`, `rockylinux9`, `rhel7`, `rhel8`, and `rhel9`.
- `decoupled` scenario: `ubuntu2404`, `rockylinux9`, `rhel7`, `rhel8`, and `rhel9`.

### Test variables

These environment variables change what the scenarios deploy. The defaults are in `.config/molecule/config.yml` and `molecule/shared/install-vars.yml`.

- `MOLECULE_DISTRO`: the operating system of the containers, default `ubuntu2404`.
- `MOLECULE_MIARECWEB_VERSION`, `MOLECULE_MIAREC_VERSION`, `MOLECULE_MIAREC_SCREEN_VERSION`, and `MOLECULE_MIAREC_LIVEMON_VERSION`: the application versions.
- `MOLECULE_POSTGRESQL_VERSION`: the PostgreSQL version, default `15`.
- `MOLECULE_PYTHON_VERSION`: the Python version. By default, the scenarios use the system Python on Ubuntu, Python 3.12 on the RedHat-based distros, and Python 3.11.16 on RHEL 7.

### What the tests check

The tests in `molecule/shared/tests/` treat the components as black boxes and never read a configuration file. Each test file covers one inventory group.

- The services run and listen on their ports. A port is open on all interfaces only when another host connects to it.
- The services run as dedicated users. The roles run the services as root by default, so `.config/molecule/config.yml` sets the users.
- MiaRec Web reaches PostgreSQL and Redis. Its `/health` endpoint reports both as `ok`, and a Celery worker runs a task that the web host sends.
- The recorder and the screen controller register their start in the database. Their `/health` endpoints report the database and Redis as `ok`.
- The REST APIs of the recorder and the screen controller answer the web and Celery hosts and reject other hosts.
- The PostgreSQL administrator cannot log in without a password, and the application user logs in with its password only.

The `default` scenario skips the tests that need a second host.

### Troubleshooting

Each container runs systemd, which uses inotify instances, and all containers share the inotify limit of the host. When the limit runs out, systemd in the next container fails to start, and the run fails with `Failed to connect to bus: No such file or directory`. To raise the limit, run these commands:

```bash
echo 'fs.inotify.max_user_instances = 1024' | sudo tee /etc/sysctl.d/99-inotify.conf
sudo sysctl -w fs.inotify.max_user_instances=1024
```
