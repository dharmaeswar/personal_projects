package com.dharma.banking.controller;
import com.dharma.banking.dto.*; import com.dharma.banking.service.ClaimService; import jakarta.validation.Valid; import java.util.List;
import org.springframework.http.HttpStatus; import org.springframework.web.bind.annotation.*;
@RestController @RequestMapping("/api/claims") public class ClaimController{
 private final ClaimService service; public ClaimController(ClaimService s){service=s;}
 @PostMapping @ResponseStatus(HttpStatus.CREATED) public ClaimResponse create(@Valid @RequestBody CreateClaimRequest r,@RequestHeader(value="Idempotency-Key",required=false) String key){return service.create(r,key);}
 @GetMapping public List<ClaimResponse> list(@RequestParam(required=false) String memberId){return service.list(memberId);}
 @GetMapping("/{id}") public ClaimResponse get(@PathVariable String id){return service.get(id);}
 @PostMapping("/{id}/advance") public ClaimResponse advance(@PathVariable String id,@RequestParam String status){return service.advance(id,status);}}
