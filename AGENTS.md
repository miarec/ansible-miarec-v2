# Guide for coding agents

This file guides coding agents that work in this repository.

## Project overview

The repository holds Ansible playbooks that deploy the MiaRec call recording applications on Linux. The Molecule tests run on Ubuntu 24.04 and RHEL 8.

The roles come from separate repositories. `roles/requirements.yml` lists them, and Ansible AWX installs them from that file. Keep the roles in that file, without version pins. `ansible-galaxy` installs them into `roles.galaxy/`, the `roles_path` of `ansible.cfg`. Never commit `roles.galaxy/`. Never put role copies into `roles/`, because Ansible searches the `roles/` directory next to a playbook before `roles_path`.

## Commands

The project uses `uv` for the Python tools. `uv.lock` pins their versions.

```bash
# Install the tools into .venv
uv sync

# Install the git hooks, which run yamllint and ansible-lint
uv run pre-commit install

# Run the linters
uv run yamllint .
uv run ansible-lint
uv run pre-commit run --all-files

# Run the Molecule scenarios
uv run molecule test -s default
uv run molecule test -s decoupled

# Run a scenario on another distro
MOLECULE_DISTRO=rhel8 uv run molecule test -s default
```

### Molecule

The repository has two scenarios:

- `default`: all components in one container, `ansible-miarec-v2-<distro>`.
- `decoupled`: one container per tier on the `ansible-miarec-v2-dec-<distro>` network. The containers are `ansible-miarec-v2-dec-db-<distro>`, `-redis-<distro>`, `-web-<distro>`, `-celery-<distro>`, `-rec-<distro>`, and `-screen-<distro>`.

`MOLECULE_DISTRO` selects the image `ghcr.io/miarec/<distro>-systemd:latest`, default `ubuntu2404`. CI runs both scenarios on `ubuntu2404` and `rhel8`. Both scenarios pass on these two values. The CI of `ansible-miarec` also tests `ubuntu2204`, `rockylinux8`, `rockylinux9`, `rhel7`, and `rhel9`, but these values are untested in this repository. Keep the RedHat and RHEL 7 branches in `molecule/shared/` and in the tests. Molecule keeps one state directory per scenario for every distro, so destroy the containers with the `MOLECULE_DISTRO` value that created them.

`.config/molecule/config.yml` holds the settings that both scenarios share. Molecule merges it into each `molecule.yml`. The shared plays live in `molecule/shared/`. Among them, `prepare.yml` prepares the RedHat-based containers. The Testinfra tests of both scenarios live in `molecule/shared/tests/`. The tests check observable behavior, such as running services, open ports, and the `/health` endpoints. They never read configuration files.

The Molecule dependency step installs the roles and collections from `roles/requirements.yml` and `collections/requirements.yml`. The scenarios skip the `letsencrypt` tag, because Let's Encrypt cannot issue a certificate for a container.

`MOLECULE_MIARECWEB_VERSION`, `MOLECULE_MIAREC_VERSION`, `MOLECULE_MIAREC_SCREEN_VERSION`, `MOLECULE_MIAREC_LIVEMON_VERSION`, and `MOLECULE_POSTGRESQL_VERSION` set the component versions. The defaults are in `.config/molecule/config.yml`. `MOLECULE_PYTHON_VERSION` sets the Python version on the RedHat-based distros.

### Run the playbooks

```bash
ansible-galaxy role install -r roles/requirements.yml
ansible-galaxy collection install -r collections/requirements.yml

# Full deployment
ansible-playbook -i <inventory> provision-all.yml

# Or separately
ansible-playbook -i <inventory> prepare-hosts.yml   # PostgreSQL, PGBouncer, Redis, Apache, Python, sox, Let's Encrypt
ansible-playbook -i <inventory> setup-miarec.yml    # MiaRec Web, Celery, recorder, screen controller, live monitoring
```

## Architecture

### Playbooks

- `provision-all.yml` imports `prepare-hosts.yml` and `setup-miarec.yml`.
- `prepare-hosts.yml` installs PostgreSQL, PGBouncer (when `install_pgbouncer` is true), Redis, Apache, Python, and sox, and requests Let's Encrypt certificates.
- `setup-miarec.yml` deploys MiaRec Web with Celery (role `miarecweb`), the call recorder (role `miarec`), the screen recording controller (role `miarec-screen`), and live monitoring (role `miarec_livemon`).
- `change-db-password.yml` sets a new database password and updates the applications.
- `disable-selinux.yml` disables SELinux.

### Inventory host groups

The playbooks expect these host groups:

- `db`: PostgreSQL and PGBouncer
- `redis`: Redis
- `web`: Apache and MiaRec Web
- `celery`: Celery workers
- `celerybeat`: Celery beat scheduler
- `recorder`: MiaRec call recorder
- `screen`: screen recording controller
- `livemon`: live monitoring

Each host must define `private_ip_address`. The playbooks use it to connect the components. `miarec_client_hosts` in `group_vars/all.yml` lists the hosts that connect to the database and Redis. `prepare-hosts.yml` allows them in PostgreSQL and PGBouncer, and binds Redis to all interfaces when one of them is another host. The REST APIs of the recorder and the screen controller answer the web and Celery hosts.

### Variables

- `group_vars/` holds the defaults: `all.yml` for every host, and `db.yml`, `redis.yml`, and `web.yml` for their groups.
- `override_vars/custom.yml` holds site-specific values. Every play loads it when it exists. Git ignores it. Start from `override_vars/custom.yml.sample`.

## Linting

- `.yamllint` repeats the internal yamllint config of ansible-lint, so both tools report the same YAML problems.
- `.ansible-lint` skips `fqcn`, `jinja[spacing]`, `name[casing]`, `name[missing]`, and `no-free-form`, like the `ansible-miarec` repository.
- `.pre-commit-config.yaml` runs both linters through `uv run`, so `uv.lock` sets their versions.
