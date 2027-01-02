package com.dharma.banking.lending;
import java.util.*; import java.util.concurrent.ConcurrentHashMap; import org.springframework.stereotype.Service;
/** Synthetic lending task-automation slice: ordered steps (credit check, compliance
 *  screening, human review, decision), guarded transitions, bounded retries with
 *  idempotent step completion, failure recovery to a review queue, audit events.
 *  No Temporal/Camunda/Conductor/Quartz/Step Functions or real lending data claimed. */
@Service public class LendingTaskAutomationService{
 public enum Step{CREDIT_CHECK,COMPLIANCE_SCREENING,HUMAN_REVIEW,DECISION}
 public enum Status{RUNNING,WAITING_REVIEW,FAILED,COMPLETED}
 public record AuditEvent(String workflowId,String event,int attempt){}
 public static final class Workflow{
  final String id,applicationId; Status status=Status.RUNNING; int stepIndex=0; int attempts=0;
  final Set<String> completedKeys=ConcurrentHashMap.newKeySet(); final List<AuditEvent> audit=new ArrayList<>();
  Workflow(String id,String app){this.id=id;this.applicationId=app;}
  public String getId(){return id;} public String getApplicationId(){return applicationId;}
  public Status getStatus(){return status;} public int getAttempts(){return attempts;}
  public Step currentStep(){return stepIndex<Step.values().length?Step.values()[stepIndex]:null;}
  public List<AuditEvent> getAudit(){return List.copyOf(audit);}}
 static final int MAX_ATTEMPTS=3;
 private final Map<String,Workflow> workflows=new ConcurrentHashMap<>();
 private final Map<String,String> idempotency=new ConcurrentHashMap<>();
 public Workflow start(String applicationId,String key){
  if(applicationId==null||applicationId.isBlank()) throw new IllegalArgumentException("applicationId required");
  if(key!=null&&idempotency.containsKey(key)) return workflows.get(idempotency.get(key));
  Workflow w=new Workflow(UUID.randomUUID().toString(),applicationId);
  w.audit.add(new AuditEvent(w.id,"STARTED:"+Step.CREDIT_CHECK,0));
  workflows.put(w.id,w); if(key!=null) idempotency.put(key,w.id); return w;}
 public Workflow get(String id){Workflow w=workflows.get(id);
  if(w==null) throw new NoSuchElementException(id); return w;}
 /** Complete current step; same idempotency key replays without advancing twice. */
 public synchronized Workflow completeStep(String id,String key){
  Workflow w=get(id);
  if(key!=null&&w.completedKeys.contains(key)) return w;
  if(w.status==Status.COMPLETED||w.status==Status.FAILED) throw new IllegalStateException("workflow "+w.status);
  if(key!=null) w.completedKeys.add(key);
  Step done=w.currentStep(); w.stepIndex++; w.attempts=0;
  w.audit.add(new AuditEvent(id,"COMPLETED:"+done,0));
  if(w.stepIndex>=Step.values().length){w.status=Status.COMPLETED; w.audit.add(new AuditEvent(id,"WORKFLOW_COMPLETED",0));}
  else if(w.currentStep()==Step.HUMAN_REVIEW){w.status=Status.WAITING_REVIEW; w.audit.add(new AuditEvent(id,"WAITING:HUMAN_REVIEW",0));}
  else w.status=Status.RUNNING;
  return w;}
 /** Fail current step: retry until MAX_ATTEMPTS, then route to failure recovery. */
 public synchronized Workflow failStep(String id){
  Workflow w=get(id);
  if(w.status==Status.COMPLETED||w.status==Status.FAILED) throw new IllegalStateException("workflow "+w.status);
  w.attempts++; w.audit.add(new AuditEvent(id,"FAILED:"+w.currentStep(),w.attempts));
  if(w.attempts>=MAX_ATTEMPTS){w.status=Status.FAILED; w.audit.add(new AuditEvent(id,"RECOVERY_QUEUE",w.attempts));}
  return w;}
 public List<Workflow> list(Status status){return workflows.values().stream()
  .filter(w->status==null||w.status==status).toList();}}
