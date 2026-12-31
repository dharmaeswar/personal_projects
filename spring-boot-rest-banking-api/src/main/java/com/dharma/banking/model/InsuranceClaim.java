package com.dharma.banking.model;
import java.math.BigDecimal; import java.util.*;
public class InsuranceClaim {
 public enum Status{SUBMITTED,IN_REVIEW,APPROVED,DENIED,PAID}
 private final String id,policyId,memberId,category; private final BigDecimal amount;
 private Status status=Status.SUBMITTED; private final List<String> events=new ArrayList<>();
 public InsuranceClaim(String id,String p,String m,String c,BigDecimal a){this.id=id;policyId=p;memberId=m;category=c;amount=a;events.add("SUBMITTED");}
 public String getId(){return id;} public String getPolicyId(){return policyId;} public String getMemberId(){return memberId;}
 public String getCategory(){return category;} public BigDecimal getAmount(){return amount;} public Status getStatus(){return status;}
 public List<String> getEvents(){return List.copyOf(events);}
 public void transition(Status next){boolean ok=switch(status){case SUBMITTED->next==Status.IN_REVIEW;case IN_REVIEW->next==Status.APPROVED||next==Status.DENIED;case APPROVED->next==Status.PAID;default->false;};
  if(!ok) throw new IllegalStateException("Invalid claim transition "+status+" -> "+next); status=next; events.add(next.name());}}
