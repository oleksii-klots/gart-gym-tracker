# version-reporting Specification

## Purpose
Defines how the running application knows which release it is, how that value is exposed, and how it
is presented to the user.

## Requirements

### Requirement: Version comes from the image build, never from a guessed default
The application version SHALL be the semver git tag of the release, injected into the image at build
time as the `GYM_VERSION` build argument and baked into the image environment. The build MUST fail
when `GYM_VERSION` is empty. The application MUST NOT fall back to a placeholder such as `unknown`
or any hardcoded literal.

#### Scenario: Released image knows its tag
- **WHEN** the release workflow builds the image for tag `v0.1.2`
- **THEN** the resulting image carries `GYM_VERSION=v0.1.2` in its environment

#### Scenario: Build without a version fails
- **WHEN** an image is built without a `GYM_VERSION` build argument
- **THEN** the build fails instead of producing an image with an empty or placeholder version

#### Scenario: Application refuses to misreport
- **WHEN** the application starts without `GYM_VERSION` present
- **THEN** it fails fast with a clear error rather than reporting a placeholder version

### Requirement: The version is exposed through the API
The application SHALL report the resolved version at `GET /api/version` as
`{"version": "vX.Y.Z"}`, and `GET /health` SHALL report that same value instead of any hardcoded
constant.

#### Scenario: Health reflects the deployed release
- **WHEN** `GET /health` is called on a container built from tag `v0.1.2`
- **THEN** the payload's `version` field is `v0.1.2`

#### Scenario: Dedicated version endpoint
- **WHEN** `GET /api/version` is called
- **THEN** it returns HTTP 200 with the version of the running build

### Requirement: The version source is guarded by tests
The repository SHALL contain tests asserting that resolution reads the injected value (and rejects
whitespace-only input), that the endpoints report it, that the UI renders it, and that the Dockerfile
requires the build argument.

#### Scenario: Guards fail if the source regresses
- **WHEN** the version source is changed back to a hardcoded literal
- **THEN** at least one test fails

### Requirement: The running UI displays the version in the app menu footer
The PWA SHALL display the running shell build version (`window.__GYM_BUILD_VERSION__` from the precached `static/build-info.js`) in the app menu footer as `GART · vX.Y.Z`, falling back to `/api/version` only when the build file carries no version; when no version is available the element SHALL stay empty rather than show a guessed placeholder.

#### Scenario: Version visible without tooling
- **WHEN** the application is opened and the user opens the app menu
- **THEN** the menu footer shows `GART ·` followed by the running shell build version string

#### Scenario: Version failure stays empty
- **WHEN** neither the shell build file nor `/api/version` provides a version
- **THEN** the menu footer version element stays empty without inventing a placeholder, and the rest of the app remains usable
