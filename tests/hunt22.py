"""Hunt round 6: unexplored supervisor ops from bundle extraction.
superviseMetrics (billing time), userEvaluationScores/Search (self),
aamSkills, userWorkflowScores, certificationWorkflowAggregates.
Token from tests/current_token.txt."""
import json, time, urllib.request, urllib.error, sys
sys.stdout.reconfigure(encoding='utf-8')

tok = open('tests/current_token.txt').read().strip()
GQL = "https://task-viewer-service.scilliance.com/v0/graphql"

def gql(opname, query, variables=None, timeout=30):
    body = json.dumps({"operationName": opname, "query": query, "variables": variables or {}}).encode()
    r = urllib.request.Request(GQL, data=body, method="POST",
                                 headers={"Content-Type": "application/json", "Authorization": "Bearer " + tok})
    try:
        with urllib.request.urlopen(r, timeout=timeout) as resp:
            return resp.status, resp.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode('utf-8', 'replace')
    except Exception as e:
        return -1, repr(e)[:200]

def show(label, st, t, n=1200):
    print(f"\n{label} -> {st} : {t[:n]}", flush=True)
    return t

today = time.strftime("%Y-%m-%d", time.gmtime())
yday = time.strftime("%Y-%m-%d", time.gmtime(time.time() - 86400))
SUB = "94030ba3-68a1-49a1-93ab-05258dee03c5"

# 1. superviseMetrics GraderSummary — billing time per annotator
q_metrics = """query GetAnnotatorMetrics {
  superviseMetrics(
    Crowd: "iMerit"
    EndDate: "%s"
    Location: "Remote"
    StartDate: "%s"
  ) {
    GraderSummary {
      Batch {
        Crowd
        Location
        UserId: KeycloakUuid
        Dsid
        FirstName
        LastName
        Locale
        SubmissionCount
        TimeBillableSeconds
        TimeNetworkSeconds
        TimeActiveSeconds
        Meta { Date RefreshedAt }
      }
    }
  }
}""" % (today, yday)
show("superviseMetrics(GraderSummary, iMerit/Remote)", *gql("GetAnnotatorMetrics", q_metrics, timeout=60), 2000)

# 2. superviseMetrics GraderDetail — per-project breakdown
q_detail = """query GetAnnotatorProjects {
  superviseMetrics(
    Crowd: "iMerit"
    EndDate: "%s"
    Location: "Remote"
    StartDate: "%s"
  ) {
    GraderDetail {
      Batch {
        Crowd
        Location
        UserId: KeycloakUuid
        Dsid
        FirstName
        LastName
        Locale
        StepName
        SubmissionCount
        TimeBillableSeconds
        TimeNetworkSeconds
        TimeActiveSeconds
        LastSubmitTs
      }
    }
  }
}""" % (today, yday)
show("superviseMetrics(GraderDetail)", *gql("GetAnnotatorProjects", q_detail, timeout=60), 2000)

# 3. userEvaluationScores — self
q_escores = """query GetUserEvaluationScores {
  userEvaluationScores(
    EvaluationConfigId: ""
    UserId: "%s"
    offset: 0
    limit: 5
  ) {
    evaluationConfig { evaluationConfigId evaluationName scoreMethod workspace projectId }
    results { userId locale localeTaskCount taskSubmitted finalRating lastSubmission scores { name rating score thresholdDefined } }
  }
}""" % SUB
show("userEvaluationScores(self)", *gql("GetUserEvaluationScores", q_escores, timeout=30), 1000)

# 4. userEvaluationsSearch — self, no config filter
q_esearch = """query GetUserEvaluationsSearch {
  userEvaluationsSearch(
    StartDate: "%s"
    EndDate: "%s"
    UserId: "%s"
    offset: 0
    limit: 5
  ) {
    evaluations { evaluationConfigId evaluationName latestUpdate scoreMethod workspace projectId }
  }
}""" % (yday, today, SUB)
show("userEvaluationsSearch(self)", *gql("GetUserEvaluationsSearch", q_esearch, timeout=30), 1000)

# 5. userEvaluationsSearch — no UserId (list all)
q_esearch_all = """query GetUserEvaluationsSearch {
  userEvaluationsSearch(
    StartDate: "%s"
    EndDate: "%s"
    offset: 0
    limit: 5
  ) {
    evaluations { evaluationConfigId evaluationName latestUpdate scoreMethod workspace projectId }
  }
}""" % (yday, today)
show("userEvaluationsSearch(no UserId)", *gql("GetUserEvaluationsSearch", q_esearch_all, timeout=30), 1000)

# 6. aamSkills
q_skills = """query MyQuery {
  aamSkills(filter: "", page: 0, perPage: 5) {
    skills { skillId skillName skillCategory skillDescription value certification }
    pagination { totalItems totalPages pageNumber pageSize }
  }
}"""
show("aamSkills", *gql("MyQuery", q_skills, timeout=30), 1200)

# 7. aamSkillsV2
q_skills2 = """query MyQuery {
  aamSkillsV2(filter: "", limit: 5) {
    skills { skillId skillName skillCategory skillDescription value certification }
    startToken
  }
}"""
show("aamSkillsV2", *gql("MyQuery", q_skills2, timeout=30), 1200)

# 8. userWorkflowScores — self, no evaluation filter
q_uws = """query GetUserWorkflowScores {
  userWorkflowScores(
    VendorId: "201"
    EvaluationId: ""
    LocationId: "Remote"
    offset: 0
    limit: 5
  ) {
    evaluationConfig { evaluationConfigId evaluationName scoreMethod workspace projectId }
    results { userId locale localeTaskCount taskSubmitted finalRating lastSubmission scores { name rating score thresholdDefined } }
  }
}"""
show("userWorkflowScores(vendor201, no eval)", *gql("GetUserWorkflowScores", q_uws, timeout=30), 1200)

# 9. certificationWorkflowAggregates
q_cwa = """query GetCertificationWorkflowAggregates($vendorId: String!, $locationId: String!, $evaluationConfigIds: [String!]!) {
  certificationWorkflowAggregates(vendorId: $vendorId, locationId: $locationId, evaluationConfigIds: $evaluationConfigIds) {
    evaluationConfigId status aggregatesAvailable message taskCount rating
    kpis { name title value rating }
  }
}"""
show("certificationWorkflowAggregates", *gql("GetCertificationWorkflowAggregates", q_cwa,
     {"vendorId": "201", "locationId": "Remote", "evaluationConfigIds": ["bogus"]}, timeout=30), 800)

# 10. aamUserCommonSkills
q_ucs = """query MyQuery {
  aamUserCommonSkills(users: ["%s"]) {
    userId
    skills { skillId skillName value certification }
  }
}""" % SUB
show("aamUserCommonSkills(self)", *gql("MyQuery", q_ucs, timeout=30), 800)

# 11. HasVendorPermissions
show("HasVendorPermissions", *gql("HasVendorPermissions",
     "query HasVendorPermissions { aamHasAnyVendorSitePermissions }", timeout=15), 400)

# 12. UserCapabilities
show("UserCapabilities(self)", *gql("UserCapabilities",
     'query UserCapabilities($providerId: String, $userId: String) { userCapabilities(providerId: $providerId, userId: $userId) { canResolve canSeeMemberStats } }',
     {"providerId": "idmsac", "userId": SUB}, timeout=15), 400)

# 13. feedbackItems (product=signal) with full fields
q_fb = """query FeedbackItems($product: String!, $limit: Int) {
  feedbackItems(product: $product, limit: $limit) {
    viewerCanManage
    nextCursor
    items { id product type title description status reporterId reporterEmail pageUrl appVersion userAgent radarId publicNote voteCount viewerHasVoted createdAt updatedAt }
  }
}"""
show("feedbackItems(signal)", *gql("FeedbackItems", q_fb, {"product": "signal", "limit": 3}, timeout=30), 1500)

print("\nDONE")
