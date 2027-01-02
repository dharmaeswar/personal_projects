package com.dharma.banking;
import com.dharma.banking.lending.LendingTaskAutomationService;
import com.dharma.banking.lending.LendingTaskAutomationService.*;
import org.junit.jupiter.api.Test; import static org.junit.jupiter.api.Assertions.*;
class LendingTaskAutomationServiceTest{
 private final LendingTaskAutomationService s=new LendingTaskAutomationService();
 @Test void startIsIdempotent(){Workflow a=s.start("app-1","k1");Workflow b=s.start("app-1","k1");
  assertEquals(a.getId(),b.getId()); assertEquals(Step.CREDIT_CHECK,a.currentStep());}
 @Test void stepsAdvanceInOrderToReviewThenComplete(){Workflow w=s.start("app-2",null);
  s.completeStep(w.getId(),"s1"); assertEquals(Step.COMPLIANCE_SCREENING,w.currentStep());
  s.completeStep(w.getId(),"s2"); assertEquals(Status.WAITING_REVIEW,w.getStatus());
  s.completeStep(w.getId(),"s3"); s.completeStep(w.getId(),"s4");
  assertEquals(Status.COMPLETED,w.getStatus()); assertNull(w.currentStep());}
 @Test void stepCompletionReplaysIdempotently(){Workflow w=s.start("app-3",null);
  s.completeStep(w.getId(),"dup"); s.completeStep(w.getId(),"dup");
  assertEquals(Step.COMPLIANCE_SCREENING,w.currentStep());}
 @Test void retriesExhaustToRecoveryQueue(){Workflow w=s.start("app-4",null);
  s.failStep(w.getId()); s.failStep(w.getId()); assertEquals(Status.RUNNING,w.getStatus());
  s.failStep(w.getId()); assertEquals(Status.FAILED,w.getStatus());
  assertTrue(w.getAudit().stream().anyMatch(e->e.event().equals("RECOVERY_QUEUE")));}
 @Test void completedWorkflowRejectsMoreSteps(){Workflow w=s.start("app-5",null);
  for(int i=0;i<4;i++) s.completeStep(w.getId(),"k"+i);
  assertThrows(IllegalStateException.class,()->s.completeStep(w.getId(),"extra"));}
 @Test void blankApplicationRejected(){assertThrows(IllegalArgumentException.class,()->s.start(" ",null));}}
