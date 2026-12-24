from emr_analytics.backend_data import *
import pytest
def test_shard_stable(): assert shard_for("PAT-1")==shard_for("PAT-1")
def test_shard_range(): assert 0<=shard_for("PAT-2",4)<4
def test_shard_bad():
 with pytest.raises(ValueError): shard_for("x",0)
def test_mask(): assert "123-45-6789" not in mask_sensitive("id 123-45-6789 a@b.com")
def test_batches(): assert [len(x) for x in ingest_batches(range(5),2)]==[2,2,1]
def test_etl_skips_bad(): assert len(etl_transform([{"patient_id":"P1","encounter_id":"E1","value":"2"},{}]))==1
def test_observability(): assert observability(etl_transform([{"patient_id":"P1","encounter_id":"E1"}]))["row_count"]==1
def test_replication_ok(): assert replication_health(100,90)["healthy"]
def test_replication_alert(): assert replication_health(1000,1)["alert"]
def test_performance(): assert performance_report([1,2],1)["rows_per_second"]==2
