"""Run the GenAI platform product-analytics report."""
from agentic_stats.platform_analytics import platform_report

if __name__ == "__main__":
    print(platform_report(), end="")
