`timescale 1ns/1ps

module tb_async_fifo;
    localparam DEPTH = 256;
    localparam WRITE_WORDS = 320;

    reg       wclk;
    reg       rclk;
    reg       wrst_n;
    reg       rrst_n;
    reg       wr_en;
    reg [7:0] wdata;
    wire      wfull;
    reg       rd_en;
    wire [7:0] rdata;
    wire      rempty;

    integer write_index;
    integer read_index;
    integer failures;

    async_fifo dut (
        .wclk   (wclk),
        .wrst_n (wrst_n),
        .wr_en  (wr_en),
        .wdata  (wdata),
        .wfull  (wfull),
        .rclk   (rclk),
        .rrst_n (rrst_n),
        .rd_en  (rd_en),
        .rdata  (rdata),
        .rempty (rempty)
    );

    function [7:0] expected_data;
        input integer index;
        begin
            expected_data = (index * 37) ^ (index >> 3) ^ 8'hA5;
        end
    endfunction

    initial begin
        wclk = 1'b0;
        forever #4 wclk = ~wclk;
    end

    initial begin
        rclk = 1'b0;
        #1.3;
        forever #6.5 rclk = ~rclk;
    end

    initial begin
        wrst_n  = 1'b0;
        rrst_n  = 1'b0;
        wr_en   = 1'b0;
        wdata   = 8'h00;
        rd_en   = 1'b0;
        failures = 0;

        repeat (3) @(negedge wclk);
        wrst_n = 1'b1;
        repeat (2) @(negedge rclk);
        rrst_n = 1'b1;

        repeat (2) @(negedge wclk);
        if (rempty !== 1'b1 || wfull !== 1'b0) begin
            $display("FAIL: reset flags are rempty=%b wfull=%b",
                     rempty, wfull);
            failures = failures + 1;
        end

        fork
            begin : writer
                for (write_index = 0; write_index < WRITE_WORDS;
                     write_index = write_index + 1) begin
                    @(negedge wclk);
                    while (wfull) begin
                        @(negedge wclk);
                    end
                    wr_en = 1'b1;
                    wdata = expected_data(write_index);
                    @(negedge wclk);
                    wr_en = 1'b0;
                end
            end

            begin : reader
                integer timeout;
                reg [7:0] captured;
                for (read_index = 0; read_index < WRITE_WORDS;
                     read_index = read_index + 1) begin
                    timeout = 0;
                    @(negedge rclk);
                    while (rempty && timeout < 2000) begin
                        @(negedge rclk);
                        timeout = timeout + 1;
                    end
                    if (rempty) begin
                        $display("FAIL: timeout waiting for read word %0d",
                                 read_index);
                        failures = failures + 1;
                    end
                    rd_en = 1'b1;
                    @(posedge rclk);
                    #0.1;
                    captured = rdata;
                    @(negedge rclk);
                    rd_en = 1'b0;
                    if (captured !== expected_data(read_index)) begin
                        $display("FAIL: word %0d expected %02x got %02x",
                                 read_index,
                                 expected_data(read_index),
                                 captured);
                        failures = failures + 1;
                    end
                end
            end
        join

        repeat (8) @(posedge rclk);
        if (!rempty) begin
            $display("FAIL: FIFO should be empty at the end");
            failures = failures + 1;
        end

        if (failures == 0) begin
            $display("PASS: %0d asynchronous FIFO words transferred",
                     WRITE_WORDS);
        end else begin
            $display("FAIL: %0d asynchronous FIFO errors", failures);
        end
        $finish;
    end
endmodule
