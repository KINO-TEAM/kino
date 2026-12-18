import { useId } from "react";
import "./pizza-rig.css";

// 원본 1254 정사각형 좌표. 같은 텍스처를 공유하고 각 관절은 독립적으로 회전한다.
const cuts = {
  leftFoot: "M496 1003 Q534 1050 591 1079 L618 1200 L601 1254 H380 V1060 Z",
  rightFoot: "M624 1081 Q689 1078 734 1016 L865 1100 V1254 H622 L611 1185Z",
  leftEye: "M496 479 A36 36 0 1 0 568 467 A36 36 0 1 0 496 479",
  rightEye: "M741 434 A33 36 0 1 0 808 422 A33 36 0 1 0 741 434",
  smile: "M609 478 L719 452 Q728 492 684 511 Q638 530 609 478",
  cheeks:
    "M380 543 Q412 473 495 476 Q502 509 548 510 L508 557 Q470 564 458 595 Q387 601 380 543 M782 465 Q808 454 811 417 Q891 401 929 462 Q866 567 786 511Z",
  book: "M625 794 L678 602 Q683 582 704 581 Q721 546 745 571 Q766 541 790 569 Q808 539 832 561 Q853 536 873 559 Q892 562 883 592 L859 671 L828 786 Q829 815 807 817 L660 833 Q643 834 637 817 Q620 815 625 794Z",
  bookArm:
    "M877 665 Q893 620 932 633 Q993 669 976 752 Q956 812 882 808 Q797 802 789 739 Q783 653 877 665",
  pencil:
    "M469 587 Q495 544 523 574 L615 657 L645 709 Q649 720 635 715 L587 704 L479 618 Q459 603 469 587",
  writeArm: "M332 714 Q332 612 432 674 Q514 607 568 647 Q631 708 524 772 Q374 862 332 714",
};

// 2개의 창에서 동시에 렌더링해도 SVG 참조가 섞이지 않게 한다.
export function PizzaRig({ writing = false }: { writing?: boolean }) {
  const id = useId();
  const piece = (name: keyof typeof cuts) => (
    <g className={`pizza-${name}`}>
      <g clipPath={`url(#${id}-${name})`}>
        <use href={`#${id}-source`} />
      </g>
    </g>
  );
  return (
    <svg
      aria-hidden="true"
      className="pizza-rig"
      data-writing={writing || undefined}
      viewBox="0 0 1254 1254"
    >
      <defs>
        <image id={id + "-source"} href="/buddies/kino-pizza.png" width="1254" height="1254" />
        {Object.entries(cuts).map(([name, d]) => (
          <clipPath key={name} id={id + "-" + name}>
            <path d={d} />
          </clipPath>
        ))}
      </defs>
      <g transform="translate(0 -58)">
        {piece("leftFoot")}
        {piece("rightFoot")}
      </g>
      <g className="pizza-torso">
        <image
          href="/buddies/pizza-body.png"
          width="1254"
          height="1165"
          preserveAspectRatio="none"
        />
        <g className="pizza-face">
          {piece("cheeks")}
          {piece("leftEye")}
          {piece("rightEye")}
          {piece("smile")}
        </g>
        <g className="pizza-hold">
          {piece("book")}
          {piece("bookArm")}
        </g>
        <g className="pizza-write">
          {piece("pencil")}
          {piece("writeArm")}
        </g>
      </g>
    </svg>
  );
}
