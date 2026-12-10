"""Demo: CI job allocates testbed drives, Jenkins job generated from code."""
import json

from ci_orchestrator.testfleet import (
    Drive, Testbed, TestFleet, generate_jenkins_job,
    render_jenkinsfile, helm_values)


def main():
    fleet = TestFleet()
    fleet.add_testbed(Testbed("tb-1", "santa-clara", "ctrl-1", ("nvme", "fw")))
    fleet.add_testbed(Testbed("tb-2", "santa-clara", "ctrl-2", ("nvme",)))
    for i in range(1, 7):
        fleet.add_drive(Drive(f"d{i}", "PX-7", 7.68, "fw-2.1",
                              testbed_id="tb-1" if i <= 4 else "tb-2"))
    alloc = fleet.allocate("fw-merge-gate#128", 3, now=1000.0,
                           firmware="fw-2.1")
    fleet.start(alloc)
    fleet.release(alloc, failed_drive_ids=(alloc.drive_ids[-1],))
    job = generate_jenkins_job("fw-merge-gate",
                               ["Build", "Unit Test", "Testbed Run"],
                               ["fw", "nvme"])
    report = {
        "allocation": {"owner": alloc.owner, "drives": alloc.drive_ids,
                       "testbed": alloc.testbed_id},
        "fleet_summary": fleet.summary(),
        "helm_values": helm_values("testfleet-api", "1.4.2"),
    }
    print(json.dumps(report, indent=2))
    print(render_jenkinsfile(job))
    print(fleet.render_ansible_inventory())
    with open("testfleet_report.json", "w") as fh:
        json.dump(report, fh, indent=2)


if __name__ == "__main__":
    main()
