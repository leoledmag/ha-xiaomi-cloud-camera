package hacreds

import "testing"

const sample = `{"version":1,"minor_version":5,"key":"core.config_entries","data":{"entries":[
 {"entry_id":"aaa","domain":"xiaomi_miot","title":"other","data":{"credentials":{"user_id":"1","pass_token":"x"}}},
 {"entry_id":"bbb","domain":"xiaomi_cloud_camera","title":"me@example.com (de)","disabled_by":null,
  "data":{"username":"me@example.com","region":"de","credentials":{"user_id":"157000540","pass_token":"V1:abc","ssecurity":"s","service_token":"t","c_user_id":"c"}}},
 {"entry_id":"ccc","domain":"xiaomi_cloud_camera","title":"off","disabled_by":"user",
  "data":{"region":"cn","credentials":{"user_id":"2","pass_token":"y"}}}
]}}`

func TestParse(t *testing.T) {
	acc, err := Parse([]byte(sample))
	if err != nil {
		t.Fatal(err)
	}
	if len(acc) != 1 {
		t.Fatalf("%+v", acc)
	}
	a := acc[0]
	if a.EntryID != "bbb" || a.Region != "de" || a.UserID != "157000540" || a.PassToken != "V1:abc" {
		t.Fatalf("%+v", a)
	}
	if got, _ := Find(acc, ""); got.EntryID != "bbb" {
		t.Fatal("find default")
	}
	if _, err = Find(acc, "zzz"); err == nil {
		t.Fatal("find missing")
	}
}

func TestParseNumericUserIDAndEmpty(t *testing.T) {
	acc, err := Parse([]byte(`{"data":{"entries":[{"entry_id":"e","domain":"xiaomi_cloud_camera","data":{"region":"sg","credentials":{"user_id":42,"pass_token":"p"}}}]}}`))
	if err != nil || acc[0].UserID != "42" {
		t.Fatalf("%+v %v", acc, err)
	}
	if _, err = Parse([]byte(`{"data":{"entries":[]}}`)); err == nil {
		t.Fatal("expected error")
	}
}
