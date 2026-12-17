package com.dharma.mortgage.exception;

import com.dharma.mortgage.dto.ErrorResponse;
import com.dharma.mortgage.service.AdvisorClientNotFoundException;
import com.dharma.mortgage.service.ApplicationNotFoundException;
import com.dharma.mortgage.service.InsufficientPointsException;
import com.dharma.mortgage.service.InvalidApplicationStateException;
import com.dharma.mortgage.service.InvalidPaymentException;
import com.dharma.mortgage.service.HoldingNotFoundException;
import com.dharma.mortgage.service.InvalidSettlementStateException;
import com.dharma.mortgage.service.InvestorPoolNotFoundException;
import com.dharma.mortgage.service.SettlementNotFoundException;
import com.dharma.mortgage.service.LoanNotFoundException;
import com.dharma.mortgage.service.RewardAccountNotFoundException;
import com.dharma.mortgage.service.SecurityEventNotFoundException;
import com.dharma.mortgage.service.InvalidTicketStateException;
import com.dharma.mortgage.service.SupportTicketNotFoundException;
import java.util.List;
import org.springframework.http.HttpStatus;
import org.springframework.http.ResponseEntity;
import org.springframework.web.bind.MethodArgumentNotValidException;
import org.springframework.web.bind.annotation.ExceptionHandler;
import org.springframework.web.bind.annotation.RestControllerAdvice;

/** One error shape for every failure: HTTP status, short error, and detail list. */
@RestControllerAdvice
public class GlobalExceptionHandler {

    @ExceptionHandler(LoanNotFoundException.class)
    public ResponseEntity<ErrorResponse> notFound(LoanNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Loan not found", List.of(ex.getMessage())));
    }

    @ExceptionHandler(ApplicationNotFoundException.class)
    public ResponseEntity<ErrorResponse> applicationNotFound(ApplicationNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Application not found", List.of(ex.getMessage())));
    }

    @ExceptionHandler(RewardAccountNotFoundException.class)
    public ResponseEntity<ErrorResponse> rewardAccountNotFound(
            RewardAccountNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Reward account not found", List.of(ex.getMessage())));
    }

    @ExceptionHandler(AdvisorClientNotFoundException.class)
    public ResponseEntity<ErrorResponse> advisorClientNotFound(
            AdvisorClientNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Advisor client not found",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(HoldingNotFoundException.class)
    public ResponseEntity<ErrorResponse> holdingNotFound(
            HoldingNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Security holding not found",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(SettlementNotFoundException.class)
    public ResponseEntity<ErrorResponse> settlementNotFound(
            SettlementNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Settlement instruction not found",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(InvalidSettlementStateException.class)
    public ResponseEntity<ErrorResponse> invalidSettlementState(
            InvalidSettlementStateException ex) {
        return ResponseEntity.status(HttpStatus.CONFLICT)
                .body(new ErrorResponse(409, "Invalid settlement state",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(SecurityEventNotFoundException.class)
    public ResponseEntity<ErrorResponse> securityEventNotFound(
            SecurityEventNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Security event not found",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(InvestorPoolNotFoundException.class)
    public ResponseEntity<ErrorResponse> investorPoolNotFound(InvestorPoolNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Investor pool not found", List.of(ex.getMessage())));
    }

    @ExceptionHandler(InsufficientPointsException.class)
    public ResponseEntity<ErrorResponse> insufficientPoints(InsufficientPointsException ex) {
        return ResponseEntity.status(HttpStatus.UNPROCESSABLE_ENTITY)
                .body(new ErrorResponse(422, "Insufficient points", List.of(ex.getMessage())));
    }

    @ExceptionHandler(InvalidApplicationStateException.class)
    public ResponseEntity<ErrorResponse> invalidApplicationState(InvalidApplicationStateException ex) {
        return ResponseEntity.status(HttpStatus.CONFLICT)
                .body(new ErrorResponse(409, "Invalid application state", List.of(ex.getMessage())));
    }

    @ExceptionHandler(InvalidPaymentException.class)
    public ResponseEntity<ErrorResponse> invalidPayment(InvalidPaymentException ex) {
        return ResponseEntity.status(HttpStatus.UNPROCESSABLE_ENTITY)
                .body(new ErrorResponse(422, "Invalid payment", List.of(ex.getMessage())));
    }

    @ExceptionHandler(SupportTicketNotFoundException.class)
    public ResponseEntity<ErrorResponse> supportTicketNotFound(
            SupportTicketNotFoundException ex) {
        return ResponseEntity.status(HttpStatus.NOT_FOUND)
                .body(new ErrorResponse(404, "Support ticket not found",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(InvalidTicketStateException.class)
    public ResponseEntity<ErrorResponse> invalidTicketState(
            InvalidTicketStateException ex) {
        return ResponseEntity.status(HttpStatus.CONFLICT)
                .body(new ErrorResponse(409, "Invalid ticket state",
                        List.of(ex.getMessage())));
    }

    @ExceptionHandler(IllegalArgumentException.class)
    public ResponseEntity<ErrorResponse> badRequest(IllegalArgumentException ex) {
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(new ErrorResponse(400, "Invalid request", List.of(ex.getMessage())));
    }

    @ExceptionHandler(MethodArgumentNotValidException.class)
    public ResponseEntity<ErrorResponse> validation(MethodArgumentNotValidException ex) {
        List<String> details = ex.getBindingResult().getFieldErrors().stream()
                .map(error -> error.getField() + ": " + error.getDefaultMessage())
                .toList();
        return ResponseEntity.status(HttpStatus.BAD_REQUEST)
                .body(new ErrorResponse(400, "Validation failed", details));
    }
}
