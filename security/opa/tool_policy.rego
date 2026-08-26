package ssc.toolgateway

default allow := false

allow if {
  input.tool == "candidate_application_status"
  input.role == "candidate"
  input.subject_id == input.args.subject_id
  input.subject_id != ""
}

allow if {
  input.tool == "candidate_admit_card_status"
  input.role == "candidate"
  input.subject_id == input.args.subject_id
  input.subject_id != ""
}

deny_reason := "authentication_required" if {
  input.role == "anonymous"
}

deny_reason := "subject_mismatch" if {
  input.role == "candidate"
  input.subject_id != input.args.subject_id
}
