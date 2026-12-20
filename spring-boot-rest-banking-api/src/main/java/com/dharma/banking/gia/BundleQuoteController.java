package com.dharma.banking.gia;
import org.springframework.http.*;import org.springframework.web.bind.annotation.*;import java.util.*;
@RestController @RequestMapping("/api/gia/bundles") public class BundleQuoteController{
 private final BundleQuoteService s; public BundleQuoteController(BundleQuoteService s){this.s=s;}
 @PostMapping public ResponseEntity<?> create(@RequestBody BundleQuoteService.BundleRequest r){try{return ResponseEntity.status(HttpStatus.CREATED).body(s.create(r));}catch(IllegalArgumentException e){return ResponseEntity.badRequest().body(Map.of("error",e.getMessage()));}}
 @GetMapping("/{id}") public ResponseEntity<?> get(@PathVariable String id){try{return ResponseEntity.ok(s.get(id));}catch(NoSuchElementException e){return ResponseEntity.status(404).body(Map.of("error",e.getMessage()));}}
 @GetMapping("/metrics") public Map<String,Long> metrics(){return s.metrics();}
}
