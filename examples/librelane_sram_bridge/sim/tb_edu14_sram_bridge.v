`timescale 1ns/1ps

module tb_edu14_sram_bridge;
    reg        src_clk;
    reg        src_rst_n;
    reg        dst_clk;
    reg        dst_rst_n;
    reg        go;
    reg  [7:0] src_start;
    reg  [8:0] dst_start;
    reg  [7:0] length;
    wire       src_busy;
    wire       done;
    wire       dst_busy;
    reg        src_load_en;
    reg  [7:0] src_load_addr;
    reg  [7:0] src_load_data;
    reg        dst_read_en;
    reg  [8:0] dst_read_addr;
    wire [7:0] dst_read_data;
    integer    index;
    integer    timeout;
    integer    failures;

    edu14_sram_bridge dut (
        .src_clk       (src_clk),
        .src_rst_n     (src_rst_n),
        .dst_clk       (dst_clk),
        .dst_rst_n     (dst_rst_n),
        .go            (go),
        .src_start     (src_start),
        .dst_start     (dst_start),
        .length        (length),
        .src_busy      (src_busy),
        .done          (done),
        .dst_busy      (dst_busy),
        .src_load_en   (src_load_en),
        .src_load_addr (src_load_addr),
        .src_load_data (src_load_data),
        .dst_read_en   (dst_read_en),
        .dst_read_addr (dst_read_addr),
        .dst_read_data (dst_read_data)
    );

    function [7:0] pattern;
        input integer position;
        begin
            pattern = (position * 29) ^ 8'h5a;
        end
    endfunction

    initial begin
        src_clk = 1'b0;
        forever #5 src_clk = ~src_clk;
    end

    initial begin
        dst_clk = 1'b0;
        #2.1;
        forever #7 dst_clk = ~dst_clk;
    end

    initial begin
        src_rst_n     = 1'b0;
        dst_rst_n     = 1'b0;
        go            = 1'b0;
        src_start     = 8'h00;
        dst_start     = 9'h000;
        length        = 8'h00;
        src_load_en   = 1'b0;
        src_load_addr = 8'h00;
        src_load_data = 8'h00;
        dst_read_en   = 1'b0;
        dst_read_addr = 9'h000;
        failures      = 0;

        repeat (3) @(posedge src_clk);
        @(negedge src_clk);
        src_rst_n = 1'b1;
        repeat (2) @(posedge dst_clk);
        @(negedge dst_clk);
        dst_rst_n = 1'b1;

        @(negedge src_clk);
        src_load_en = 1'b1;
        for (index = 0; index < 256; index = index + 1) begin
            src_load_addr = index[7:0];
            src_load_data = pattern(index);
            @(negedge src_clk);
        end
        src_load_en = 1'b0;

        go        = 1'b1;
        src_start = 8'h00;
        dst_start = 9'd256;
        length    = 8'h00;
        @(negedge src_clk);
        go = 1'b0;

        timeout = 0;
        while (!done && timeout < 10000) begin
            @(posedge src_clk);
            #0.1;
            timeout = timeout + 1;
        end
        if (!done || src_busy) begin
            $display("FAIL: transfer timed out done=%b busy=%b",
                     done, src_busy);
            failures = failures + 1;
        end

        repeat (4) @(posedge dst_clk);
        if (dst_busy) begin
            $display("FAIL: destination still busy after transfer");
            failures = failures + 1;
        end

        @(negedge dst_clk);
        dst_read_en = 1'b1;
        for (index = 0; index < 256; index = index + 1) begin
            dst_read_addr = 9'd256 + index[8:0];
            @(posedge dst_clk);
            #0.1;
            if (dst_read_data !== pattern(index)) begin
                if (failures < 8)
                    $display("FAIL: dst[%0d] expected %02x got %02x",
                             index, pattern(index), dst_read_data);
                failures = failures + 1;
            end
            @(negedge dst_clk);
        end
        dst_read_en = 1'b0;

        if (failures == 0)
            $display("PASS: 256-byte dual-clock SRAM bridge transfer");
        else
            $display("FAIL: %0d SRAM bridge errors", failures);
        $finish;
    end
endmodule
