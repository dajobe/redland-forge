# Changelog

All notable changes to Redland Forge are documented here.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic
Versioning](https://semver.org/spec/v2.0.0.html).

## [1.0.7] - 2026-12-25

### Changed

- Updated the minimum paramiko version from 3.3.1 to 5.1.0 and added a minimum
  cryptography version of 48.0.0. paramiko 5 removed SHA-1 key exchange and
  SHA-1 RSA signatures, so hosts that offer nothing newer can no longer be used.
- Updated minimum Python requirement from 3.9 to 3.11. This applies to the
  machine running Redland Forge, not to the build hosts.
- SSH protocol errors now include the underlying reason, such as "no acceptable
  kex algorithm", instead of only "SSH protocol error".
- Development tools are now installed from the `dev` dependency group instead of
  the `dev` extra, and ruff replaces flake8. A Makefile provides `make check`,
  `make test` and `make fmt`, and `make install-hooks` installs a pre-commit
  hook.

### Fixed

- Connecting to hosts whose SSH server accepts only post-quantum key exchange
  now works when the server offers `mlkem768x25519-sha256`. Servers that offer
  only `sntrup761x25519-sha512`, such as OpenSSH 9.6 restricted to post-quantum
  methods, still cannot be used because paramiko does not support it.

## [1.0.6] - 2026-10-19

### Added

- Failure diagnostics in the build summary. Each FAILED host now shows the build
  step that was running (configure, make, check or install) and the last lines
  of that step's output under the summary table, so the cause is visible without
  opening the full log. Lines containing error messages are preferred and
  highlighted, long lines wrap to the terminal width, and the remote build agent
  now reports the tail of a failed step's captured output and the path of its
  full log.
- `--failure-lines N` option and `Config.FAILURE_SUMMARY_LINES` setting to
  control how many lines are shown (default 10, 0 disables).

### Changed

- The build summary no longer prints `===` rule lines, and the status column and
  overall result are coloured when colour output is enabled.

### Fixed

- Fixed display flicker. The renderer no longer clears the screen and reprints
  everything on every frame; it composes each frame in a screen buffer and
  writes only the rows that changed, in one write.
- Key presses now render on the next loop pass instead of waiting for the next
  timer tick.
- Long lines in full-screen mode are clipped to the terminal width instead of
  wrapping and shifting the rows below them.

## [1.0.5] - 2025-09-24

### Fixed

- Complete MyPy type checking resolution - all type errors fixed.
- Added comprehensive type annotations across all modules.
- Fixed type mismatches (float vs int, None vs callable).
- Resolved optional type handling with proper None checks.
- Updated minimum Python requirement from 3.7 to 3.9 for better dependency
  compatibility.

### Changed

- Enhanced type safety with proper forward references and type guards.
- Improved callback parameter handling in input system.
- All 408 tests continue to pass with enhanced type checking.

## [1.0.4] - 2025-09-14

- Added `--version` option to display version information
- Centralized version management with single source of truth in pyproject.toml
- Updated minimum Python version requirement to 3.7 (was 3.6)

## [1.0.3] - 2025-09-13

- MyPy type checking fixes with 48% error reduction (84 to 44 errors).
- Enhanced type safety across core modules with proper type annotations.

## [1.0.2] - 2025-09-13

- Fixed hardcoded build-agent path resolution in BuildTUI initialization.
- Moved build-agent.py into package structure for proper distribution.
- Improved uvx installation compatibility and script location handling.

## [1.0.1] - 2025-09-13

- Added entry points for `uvx` support and package installation
- Updated build-agent packaging to be included as package data rather than
  executable.

## [1.0.0] - 2025-09-12

### Added

- Complete terminal user interface (TUI) for monitoring parallel builds across
  remote hosts
- Real-time progress tracking with live updates every 100ms
- Build timing cache system with persistent JSON storage and intelligent ETA
  calculation
- Auto-exit functionality with configurable countdown and build completion
  detection
- Enhanced navigation system with full-screen mode, interactive menus, and log
  scrolling
- Comprehensive test suite with 408 unit tests covering all major components
- Modular architecture with clear separation of concerns (SSH, UI, data
  management)
- Host visibility management for large-scale deployments
- Automatic build step detection (extract → configure → make → check → install)
- Color-coded status indicators and progress bars with adaptive terminal layouts
- Centralized configuration system with command-line options for all features

### Changed

- Migrated from shell scripts to modern Python 3 with type hints and proper
  error handling
- Implemented observer pattern for build state changes and strategy pattern for
  layouts
- Enhanced SSH connection management with parallel execution and connection
  pooling
- Added structured logging with debug/info separation and comprehensive error
  classification

### Technical Details

- Blessed-based terminal interface with responsive updates and keyboard input
  handling
- Output buffer limits and memory management for large-scale operations
- Mock-based testing for external dependencies (SSH, filesystem)
- Cross-platform compatibility from macOS to Linux variants
- Security features including input validation, connection timeouts, and SSH key
  management

## [0.5.0] - 2025-08

### Added

- Build timing cache with configurable retention (30 days, 5 builds per host
  default)
- Auto-exit manager with visual countdown display and build summary reporting
- Enhanced navigation with full-screen mode and interactive menu system
- Log scrolling support with PAGE UP/DOWN and HOME/END keys
- Visual focus indicators with colored borders for selected hosts

### Changed

- Improved cache key normalization using user@hostname format
- Enhanced progress estimation based on historical timing data
- Added build completion callbacks and result collection

## [0.4.0] - 2025-07

### Added

- Complete terminal user interface foundation with blessed library
- Modular architecture with dedicated SSH, UI, and data management modules
- Real-time build monitoring across multiple hosts
- Adaptive terminal layouts that respond to window resizing
- Build step detection and statistics tracking
- Keyboard navigation and input handling

### Changed

- Migrated core functionality from shell scripts to Python classes
- Implemented proper error handling and connection recovery
- Added output buffering and truncation for performance

## [0.3.0] - 2024-07

### Added

- Python 3 rewrite with type hints and modern features
- Real-time streaming output from remote builds
- Intelligent color support with terminal detection
- Host file support with comment parsing
- Enhanced build summaries with success/failure statistics
- Structured logging and return code tracking

### Changed

- Replaced manual option parsing with argparse
- Adopted pathlib for cross-platform file operations
- Improved error handling and user feedback

## [0.2.0] - 2006-2023

### Added

- Enhanced error detection and build artifact cleanup
- Build time calculation and performance monitoring
- Dynamic library path management for different architectures
- Berkeley DB version detection (versions 2, 3, 4)
- CPU core detection for parallel make execution (`make -j$ncpus`)
- Compiler output integration into build summaries

### Changed

- Improved cross-platform compatibility for various Unix systems
- Enhanced GNU make detection across different environments
- Added config.guess location discovery for architecture detection

## [0.1.0] - 2003-2005

### Added

- Initial remote build execution framework using SSH
- Basic time tracking and build status reporting
- Support for autoconf build sequence (configure, make, make check, make
  install)
- JDK detection and path management for Java language bindings
- Architecture-specific handling for macOS and various Unix variants
- Language binding support for C#, TCL, Python, and others
- Basic build artifact cleanup and remote directory management

### Changed

- Established foundation for cross-platform build testing
- Implemented core SSH-based remote execution patterns
