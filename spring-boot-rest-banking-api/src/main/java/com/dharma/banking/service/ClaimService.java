package com.dharma.banking.service;
import com.dharma.banking.dto.*; import com.dharma.banking.model.InsuranceClaim;
import java.util.*; import java.util.concurrent.ConcurrentHashMap; import org.springframework.stereotype.Service;
@Service public class ClaimService{
 private final Map<String,InsuranceClaim> claims=new ConcurrentHashMap<>(); private final Map<String,String> idempotency=new ConcurrentHashMap<>();
 public ClaimResponse create(CreateClaimRequest r,String key){
  if(key!=null&&idempotency.containsKey(key)) return ClaimResponse.of(claims.get(idempotency.get(key)));
  InsuranceClaim c=new InsuranceClaim(UUID.randomUUID().toString(),r.getPolicyId(),r.getMemberId(),r.getCategory(),r.getAmount());
  claims.put(c.getId(),c); if(key!=null) idempotency.put(key,c.getId()); return ClaimResponse.of(c);}
 public ClaimResponse get(String id){InsuranceClaim c=claims.get(id); if(c==null) throw new AccountNotFoundException(id); return ClaimResponse.of(c);}
 public ClaimResponse advance(String id,String status){InsuranceClaim c=claims.get(id); if(c==null) throw new AccountNotFoundException(id);
  c.transition(InsuranceClaim.Status.valueOf(status)); return ClaimResponse.of(c);}
 public List<ClaimResponse> list(String memberId){return claims.values().stream().filter(c->memberId==null||c.getMemberId().equals(memberId)).map(ClaimResponse::of).toList();}}
