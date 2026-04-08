class OpenMonitor < Formula
  include Language::Python::Virtualenv

  desc "AI session result validator with auto-repair for Claude Code, Codex, OpenClaw"
  homepage "https://github.com/liasy032/open-monitor"
  license "MIT"

  # Stable release — update url and sha256 after tagging a GitHub release.
  # To generate the sha256:
  #   curl -L https://github.com/liasy032/open-monitor/archive/refs/tags/v0.2.0.tar.gz | shasum -a 256
  url "https://github.com/liasy032/open-monitor/archive/refs/tags/v0.2.0.tar.gz"
  sha256 "FILL_IN_AFTER_RELEASE"

  # HEAD install (always latest main):
  #   brew install --HEAD liasy032/tap/open-monitor
  head "https://github.com/liasy032/open-monitor.git", branch: "main"

  depends_on "python@3.11"

  def install
    virtualenv_install_with_resources
  end

  test do
    system bin/"open-monitor", "--version"
    # Verify init command is accessible.
    system bin/"open-monitor", "init", "--help"
  end
end
