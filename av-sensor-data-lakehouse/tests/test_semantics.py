from lakehouse.semantics import Scene, semantic_tags, mine_edge_cases, dataset_coverage, select_eval_set

def scenes():
    return [Scene("s1",("highway","day"),25,5.0), Scene("s2",("unprotected_left","occluded_pedestrian"),3,1.5),
            Scene("s3",("highway","day"),24,6.0), Scene("s4",("construction_zone",),0,9.0,True)]

def test_tags_derive_near_miss_and_dropout():
    assert "near_miss" in semantic_tags(scenes()[1])
    assert {"ego_stopped","sensor_dropout"} <= semantic_tags(scenes()[3])

def test_mining_ranks_rare_first():
    mined=mine_edge_cases(scenes(),top_k=2)
    assert mined[0][0]=="s2" and mined[0][1]>mined[1][1]

def test_coverage_reports_missing():
    cov=dataset_coverage(scenes(),["highway","unprotected_left","snow"])
    assert cov["missing"]==["snow"] and cov["coverage"]==round(2/3,6)

def test_eval_set_covers_required():
    chosen=select_eval_set(scenes(),["highway","construction_zone","occluded_pedestrian"])
    cov=dataset_coverage(chosen,["highway","construction_zone","occluded_pedestrian"])
    assert cov["coverage"]==1.0 and len(chosen)<=3

def test_empty_inputs():
    assert mine_edge_cases([],5)==[]
    assert dataset_coverage([],[])["coverage"]==1.0
