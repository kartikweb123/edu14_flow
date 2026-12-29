`timescale 1ns/1ps

module tb_edu14_crc8;
    reg         clk;
    reg         rst_n;
    reg         clear;
    reg         start;
    reg         valid;
    reg         last;
    reg  [7:0]  data;
    wire [7:0]  crc;
    wire [15:0] byte_count;
    wire        busy;
    wire        done;
    integer     index;
    integer     failures;
    reg  [71:0] message;

    edu14_crc8 dut (
        .clk        (clk),
        .rst_n      (rst_n),
        .clear      (clear),
        .start      (start),
        .valid      (valid),
        .last       (last),
        .data       (data),
        .crc        (crc),
        .byte_count (byte_count),
        .busy       (busy),
        .done       (done)
    );

    initial begin
        clk = 1'b0;
        forever #4 clk = ~clk;
    end

    initial begin
        rst_n    = 1'b0;
        clear    = 1'b0;
        start    = 1'b0;
        valid    = 1'b0;
        last     = 1'b0;
        data     = 8'h00;
        failures = 0;
        message  = "123456789";

        repeat (2) @(posedge clk);
        @(negedge clk);
        rst_n = 1'b1;
        start = 1'b1;
        @(posedge clk);
        @(negedge clk);
        start = 1'b0;

        for (index = 0; index < 9; index = index + 1) begin
            valid = 1'b1;
            data  = message[71 - index * 8 -: 8];
            last  = (index == 8);
            @(posedge clk);
            @(negedge clk);
        end
        valid = 1'b0;
        last  = 1'b0;

        if (!done || busy || byte_count !== 16'd9 || crc !== 8'hf4) begin
            $display("FAIL: CRC=%02x count=%0d busy=%b done=%b",
                     crc, byte_count, busy, done);
            failures = failures + 1;
        end

        clear = 1'b1;
        @(posedge clk);
        @(negedge clk);
        clear = 1'b0;
        if (crc !== 8'h00 || byte_count !== 16'd0 || done || busy) begin
            $display("FAIL: clear did not reset CRC state");
            failures = failures + 1;
        end

        if (failures == 0)
            $display("PASS: CRC-8 result f4 over 9 bytes");
        else
            $display("FAIL: %0d CRC-8 errors", failures);
        $finish;
    end
endmodule
