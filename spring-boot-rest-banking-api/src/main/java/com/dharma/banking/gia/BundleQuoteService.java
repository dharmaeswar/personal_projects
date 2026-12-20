package com.dharma.banking.gia;
import org.springframework.stereotype.Service;
import java.math.*;import java.util.*;import java.util.concurrent.*;
@Service public class BundleQuoteService{
 public record PartnerQuote(String carrier,String product,BigDecimal monthlyPremium,String status){}
 public record BundleRequest(String customerRef,List<PartnerQuote> quotes,String idempotencyKey){}
 public record BundleQuote(String id,String customerRef,List<PartnerQuote> accepted,List<String> rejected,BigDecimal monthlyTotal,String status){}
 private final Map<String,BundleQuote> byId=new ConcurrentHashMap<>(); private final Map<String,String> keys=new ConcurrentHashMap<>();
 public synchronized BundleQuote create(BundleRequest r){
  if(r==null||r.customerRef()==null||r.customerRef().isBlank()||r.quotes()==null||r.quotes().isEmpty()) throw new IllegalArgumentException("customerRef and quotes required");
  if(r.idempotencyKey()!=null&&keys.containsKey(r.idempotencyKey())) return byId.get(keys.get(r.idempotencyKey()));
  List<PartnerQuote> ok=new ArrayList<>(); List<String> bad=new ArrayList<>(); Set<String> seen=new HashSet<>();
  for(PartnerQuote q:r.quotes()){
   String key=(q.carrier()==null?"":q.carrier().trim().toLowerCase())+"|"+(q.product()==null?"":q.product().trim().toUpperCase());
   if(q.carrier()==null||q.carrier().isBlank()||q.product()==null||q.product().isBlank()||q.monthlyPremium()==null||q.monthlyPremium().signum()<=0||!"QUOTED".equalsIgnoreCase(q.status())||!seen.add(key)) bad.add(key); else ok.add(new PartnerQuote(q.carrier().trim(),q.product().trim().toUpperCase(),q.monthlyPremium().setScale(2,RoundingMode.HALF_UP),"QUOTED"));
  }
  BigDecimal total=ok.stream().map(PartnerQuote::monthlyPremium).reduce(BigDecimal.ZERO,BigDecimal::add).setScale(2,RoundingMode.HALF_UP);
  BundleQuote b=new BundleQuote(UUID.randomUUID().toString(),r.customerRef(),List.copyOf(ok),List.copyOf(bad),total,ok.isEmpty()?"REJECTED":"QUOTED");
  byId.put(b.id(),b); if(r.idempotencyKey()!=null)keys.put(r.idempotencyKey(),b.id()); return b;
 }
 public BundleQuote get(String id){BundleQuote b=byId.get(id); if(b==null)throw new NoSuchElementException("bundle not found"); return b;}
 public Map<String,Long> metrics(){Map<String,Long>m=new TreeMap<>(); byId.values().forEach(b->m.merge(b.status(),1L,Long::sum)); return m;}
}
