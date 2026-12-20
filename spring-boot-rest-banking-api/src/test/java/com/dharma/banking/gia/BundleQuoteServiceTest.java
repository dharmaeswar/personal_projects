package com.dharma.banking.gia;
import org.junit.jupiter.api.Test;import static org.junit.jupiter.api.Assertions.*;import java.math.BigDecimal;import java.util.List;
class BundleQuoteServiceTest{
 BundleQuoteService.PartnerQuote q(String c,String p,String v,String s){return new BundleQuoteService.PartnerQuote(c,p,new BigDecimal(v),s);}
 @Test void totalsAcceptedQuotes(){var s=new BundleQuoteService();var b=s.create(new BundleQuoteService.BundleRequest("cust-1",List.of(q("Partner A","HOME","100.005","QUOTED"),q("Partner B","RENTERS","25","quoted")),null));assertEquals(new BigDecimal("125.01"),b.monthlyTotal());assertEquals("QUOTED",b.status());}
 @Test void rejectsDuplicateCarrierProduct(){var s=new BundleQuoteService();var b=s.create(new BundleQuoteService.BundleRequest("c",List.of(q("A","HOME","10","QUOTED"),q("a","home","11","QUOTED")),null));assertEquals(1,b.accepted().size());assertEquals(1,b.rejected().size());}
 @Test void rejectsBadPremiumAndStatus(){var s=new BundleQuoteService();var b=s.create(new BundleQuoteService.BundleRequest("c",List.of(q("A","HOME","0","QUOTED"),q("B","AUTO","10","DECLINED")),null));assertEquals("REJECTED",b.status());assertEquals(2,b.rejected().size());}
 @Test void idempotentReplay(){var s=new BundleQuoteService();var r=new BundleQuoteService.BundleRequest("c",List.of(q("A","HOME","10","QUOTED")),"k1");assertEquals(s.create(r).id(),s.create(r).id());}
 @Test void validatesRequest(){var s=new BundleQuoteService();assertThrows(IllegalArgumentException.class,()->s.create(new BundleQuoteService.BundleRequest("",List.of(),null)));}
 @Test void getAndMetrics(){var s=new BundleQuoteService();var b=s.create(new BundleQuoteService.BundleRequest("c",List.of(q("A","HOME","10","QUOTED")),null));assertEquals(b,s.get(b.id()));assertEquals(1L,s.metrics().get("QUOTED"));assertThrows(java.util.NoSuchElementException.class,()->s.get("missing"));}
}
